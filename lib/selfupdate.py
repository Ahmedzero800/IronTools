# -*- coding: utf-8 -*-
"""IronTools self-update.

Every time Revit starts or pyRevit reloads, startup.py calls start(). It:
  1. fetches GitHub on a background thread (Revit is never blocked, offline is fine);
  2. if the folder is behind GitHub, moves aside any untracked / ignored local file that
     would block the update (old preview pictures, for example) to
     %APPDATA%\\pyRevit\\IronTools-Backups\\update-<time>\\ - nothing is deleted;
  3. fast-forwards the folder to GitHub;
  4. reloads pyRevit once, so the new version is what you use.

It never touches local commits or files you edited that are tracked by git: then it
skips the update and shows a note in Revit's InfoCenter (top-right balloon).
pyRevit's own Update button fails in that case with only a quiet log line.

Turn it off on one PC: create an empty file named  no-autoupdate  in
%APPDATA%\\pyRevit\\IronTools\\.   A log is kept in  %APPDATA%\\pyRevit\\IronTools\\update.log.

plan_update() is plain Python (tested in tests/test_selfupdate.py); the rest runs in Revit.
"""

import os
import time

APPDATA_DIR = os.path.join(os.environ.get("APPDATA", u""), u"pyRevit", u"IronTools")
BACKUP_ROOT = os.path.join(os.environ.get("APPDATA", u""), u"pyRevit", u"IronTools-Backups")
OFF_FILE = os.path.join(APPDATA_DIR, u"no-autoupdate")
LOG_FILE = os.path.join(APPDATA_DIR, u"update.log")

RELOAD_WINDOW_S = 90      # reload by itself only this soon after Revit start / reload
FAST_IDLE_S = 120         # keep Revit's Idling event coming while the fetch runs
RUNNING_STALE_S = 300     # a check older than this is treated as dead

_KEY = "IronTools.SelfUpdate."


# ------------------------------------------------------------------
# Decision (plain Python)
# ------------------------------------------------------------------
def _norm(path):
    return path.replace("\\", "/").strip("/").lower()


def plan_update(ahead, behind, incoming, local):
    """What to do with the folder.

    ahead / behind: commits the local branch is ahead of / behind GitHub.
    incoming: paths GitHub adds, changes, deletes or renames (old and new name).
    local: {path: 'untracked' | 'ignored' | 'modified'} for every local change.

    Returns (kind, paths):
      ('none', [])        already up to date
      ('ahead', [])       local commits: never touched (a developer's copy)
      ('edited', paths)   tracked files edited here that GitHub also changes: skip
      ('update', paths)   update; first move these untracked / ignored files aside
    """
    if not behind:
        return ("none", [])
    if ahead:
        return ("ahead", [])
    inc = set(_norm(p) for p in incoming if p)
    parents = set()
    for p in inc:
        parts = p.split("/")
        for i in range(1, len(parts)):
            parents.add("/".join(parts[:i]))
    move, edited = [], []
    for path in sorted(local):
        n = _norm(path)
        if n not in inc and n not in parents:
            continue
        if local[path] in ("untracked", "ignored"):
            move.append(path)
        else:
            edited.append(path)
    if edited:
        return ("edited", edited)
    return ("update", move)


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------
def ext_dir():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def log(msg):
    try:
        if not os.path.isdir(APPDATA_DIR):
            os.makedirs(APPDATA_DIR)
        lines = []
        if os.path.isfile(LOG_FILE):
            with open(LOG_FILE, "r") as fh:
                lines = fh.read().splitlines()[-300:]
        lines.append(u"{}  {}".format(time.strftime("%Y-%m-%d %H:%M:%S"), msg))
        with open(LOG_FILE, "w") as fh:
            fh.write(u"\n".join(lines) + u"\n")
    except Exception:
        pass


def _get(name):
    from System import AppDomain
    return AppDomain.CurrentDomain.GetData(_KEY + name)


def _set(name, value):
    from System import AppDomain
    AppDomain.CurrentDomain.SetData(_KEY + name, value)


# ------------------------------------------------------------------
# Git work (LibGit2Sharp, the library pyRevit itself uses)
# ------------------------------------------------------------------
def _local_state(lg, repo):
    opts = lg.StatusOptions()
    opts.IncludeUntracked = True
    opts.RecurseUntrackedDirs = True
    opts.IncludeIgnored = True
    opts.RecurseIgnoredDirs = True
    out = {}
    for e in repo.RetrieveStatus(opts):
        s = e.State
        if s == lg.FileStatus.Unaltered:
            continue
        if (s & lg.FileStatus.Ignored) == lg.FileStatus.Ignored:
            out[e.FilePath] = "ignored"
        elif s == lg.FileStatus.NewInWorkdir:
            out[e.FilePath] = "untracked"
        else:
            out[e.FilePath] = "modified"
    return out


def _move_aside(root, paths):
    """Move files to a fresh backup folder, keeping their sub-folders. Returns the folder."""
    if not paths:
        return None
    dest = os.path.join(BACKUP_ROOT, u"update-" + _stamp())
    for rel in paths:
        src = os.path.join(root, rel.replace("/", os.sep))
        dst = os.path.join(dest, rel.replace("/", os.sep))
        if not os.path.isdir(os.path.dirname(dst)):
            os.makedirs(os.path.dirname(dst))
        os.rename(src, dst)
    return dest


def _put_back(root, backup, paths):
    for rel in paths:
        src = os.path.join(backup, rel.replace("/", os.sep))
        dst = os.path.join(root, rel.replace("/", os.sep))
        try:
            if os.path.exists(src) and not os.path.exists(dst):
                if not os.path.isdir(os.path.dirname(dst)):
                    os.makedirs(os.path.dirname(dst))
                os.rename(src, dst)
        except Exception:
            pass


def check_and_update(lg, root):
    """Fetch, decide and (maybe) fast-forward. Safe on a background thread. Returns a dict."""
    from System import DateTimeOffset
    repo = lg.Repository(root)
    try:
        head = repo.Head
        if head.Tip is None or head.TrackedBranch is None:
            return {"result": "nobranch"}
        lg.Commands.Fetch(repo, head.RemoteName, [], lg.FetchOptions(), None)
        head = repo.Head
        tracked = head.TrackedBranch
        if tracked.Tip is None:
            return {"result": "nobranch"}
        old = head.Tip.Sha[:7]
        div = repo.ObjectDatabase.CalculateHistoryDivergence(head.Tip, tracked.Tip)
        ahead, behind = div.AheadBy or 0, div.BehindBy or 0
        incoming, local = [], {}
        if behind and not ahead:
            for c in repo.Diff.Compare[lg.TreeChanges](head.Tip.Tree, tracked.Tip.Tree):
                incoming.append(c.Path)
                if c.OldPath and c.OldPath != c.Path:
                    incoming.append(c.OldPath)
            local = _local_state(lg, repo)
        kind, paths = plan_update(ahead, behind, incoming, local)
        info = {"result": kind, "from": old, "to": tracked.Tip.Sha[:7],
                "ahead": ahead, "behind": behind, "paths": paths}
        if kind != "update":
            return info

        backup = _move_aside(root, paths)
        info["backup"] = backup
        opts = lg.MergeOptions()
        opts.FastForwardStrategy = lg.FastForwardStrategy.FastForwardOnly
        sig = lg.Signature("IronTools", "irontools@localhost", DateTimeOffset.Now)
        try:
            repo.Merge(tracked, sig, opts)
        except Exception:
            if backup:
                _put_back(root, backup, paths)
            raise
        info["to"] = repo.Head.Tip.Sha[:7]
        info["result"] = "updated" if info["to"] != old else "none"
        return info
    finally:
        repo.Dispose()


# ------------------------------------------------------------------
# Revit side (called from startup.py on Revit's main thread)
# ------------------------------------------------------------------
def _balloon(header, text):
    try:
        from pyrevit import forms
        forms.show_balloon(header, text)
    except Exception as err:
        log(u"balloon failed: {}".format(err))


def _finish(out, started):
    kind = out.get("result")
    if kind == "updated":
        moved = out.get("paths") or []
        log(u"updated {} -> {}{}".format(out.get("from"), out.get("to"),
            u" (moved {} file(s) to {})".format(len(moved), out.get("backup")) if moved else u""))
        if time.time() - started <= RELOAD_WINDOW_S:
            _balloon(u"IronTools", u"Updated to {}. Reloading pyRevit...".format(out.get("to")))
            from pyrevit.loader import sessionmgr
            sessionmgr.reload_pyrevit()
        else:
            _balloon(u"IronTools", u"Updated to {}. Click pyRevit > Reload to use it.".format(out.get("to")))
    elif kind == "edited":
        paths = out.get("paths") or []
        log(u"update {} -> {} skipped: edited here: {}".format(out.get("from"), out.get("to"), u", ".join(paths)))
        if _get("warned") != out.get("to"):
            _set("warned", out.get("to"))
            _balloon(u"IronTools update waiting",
                     u"{} file(s) of the IronTools folder were edited on this PC ({}). "
                     u"Run IronTools-Setup > Update to get the new version (your copy is backed up)."
                     .format(len(paths), paths[0]))
    elif kind == "error":
        log(u"check failed: {}".format(out.get("error")))
    elif kind == "none":
        log(u"up to date ({})".format(out.get("from")))
    elif kind == "ahead":
        log(u"local commits ({} ahead, {} behind): not updated".format(out.get("ahead"), out.get("behind")))


def start(uiapp):
    """Begin a background update check. Never raises."""
    try:
        root = ext_dir()
        if os.path.isfile(OFF_FILE) or not os.path.isdir(os.path.join(root, ".git")):
            return
        running = _get("running")
        if running and time.time() - float(running) < RUNNING_STALE_S:
            return  # a check from the previous load is still going
        from pyrevit.coreutils import git as pgit
        lg = pgit.libgit

        generation = (_get("generation") or 0) + 1
        _set("generation", generation)
        _set("running", str(time.time()))
        started = time.time()
        box = {"out": None}

        def work():
            try:
                box["out"] = check_and_update(lg, root)
            except Exception as err:
                box["out"] = {"result": "error", "error": u"{}".format(err)}
            finally:
                _set("running", None)

        def on_idle(sender, args):
            try:
                if _get("generation") != generation:  # pyRevit reloaded since: let the new one work
                    uiapp.Idling -= on_idle
                    return
                if box["out"] is None:
                    if time.time() - started < FAST_IDLE_S:
                        args.SetRaiseWithoutDelay()
                    return
                uiapp.Idling -= on_idle
                _finish(box["out"], started)
            except Exception as err:
                log(u"idle step failed: {}".format(err))
                try:
                    uiapp.Idling -= on_idle
                except Exception:
                    pass

        import threading
        uiapp.Idling += on_idle
        t = threading.Thread(target=work)
        t.daemon = True
        t.start()
    except Exception as err:
        _set("running", None)
        log(u"could not start: {}".format(err))
