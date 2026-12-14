# -*- coding: utf-8 -*-
"""Find the runs (buses) that supports sit on, without picking them: used by Fix Spacing for
"Inside the active view". Only reads the model.

- Supports with a saved bus id: the pipes between the two furthest ones, followed through the
  fittings (shortest way). A bus that cannot be followed is reported, never guessed.
- Supports without a bus id: the straight run through their pipe (tees straight on, elbows and
  other 2-way fittings followed)."""
import heapq

from pyrevit import DB
import hangergen as hg

MAX_WALK = hg.mm(300000)        # give up when a bus is not connected within this length
_THROUGH = set(int(c) for c in (DB.BuiltInCategory.OST_PipeFitting,
                                DB.BuiltInCategory.OST_PipeAccessory))


def _connectors(el):
    try:
        mgr = el.MEPModel.ConnectorManager if isinstance(el, DB.FamilyInstance) else el.ConnectorManager
        return [c for c in mgr.Connectors if c.ConnectorType != DB.ConnectorType.Logical]
    except Exception:
        return []


def _joined(conn, owner_id):
    """Connectors of other elements joined to this one."""
    out = []
    try:
        for rc in conn.AllRefs:
            if rc.ConnectorType != DB.ConnectorType.Logical and rc.Owner is not None \
                    and rc.Owner.Id != owner_id:
                out.append(rc)
    except Exception:
        pass
    return out


def _passes(el):
    try:
        return isinstance(el, DB.FamilyInstance) and hg.id_int(el.Category.Id) in _THROUGH
    except Exception:
        return False


class Network(object):
    """Pipes joined through fittings and accessories (cached)."""

    def __init__(self):
        self._near = {}

    def neighbours(self, pipe):
        """Every pipe reached from this one through fittings / accessories only."""
        uid = pipe.UniqueId
        if uid in self._near:
            return self._near[uid]
        found = {}
        seen = set([hg.id_int(pipe.Id)])
        todo = [pipe]
        while todo:
            el = todo.pop()
            for c in _connectors(el):
                for rc in _joined(c, el.Id):
                    other = rc.Owner
                    key = hg.id_int(other.Id)
                    if key in seen:
                        continue
                    seen.add(key)
                    if hg.is_pipe(other, "pipe"):
                        found[other.UniqueId] = other
                    elif _passes(other):
                        todo.append(other)
        self._near[uid] = list(found.values())
        return self._near[uid]

    def _reach(self, start, targets):
        """Shortest ways from start: ({uid: length}, {uid: previous pipe}, {uid: pipe}).
        Stops when every target (set of uids) is reached."""
        left = set(targets)
        dist, prev, pipes = {start.UniqueId: 0.0}, {}, {start.UniqueId: start}
        done = set()
        heap = [(0.0, start.UniqueId)]
        while heap and left:
            d, uid = heapq.heappop(heap)
            if uid in done:
                continue
            done.add(uid)
            left.discard(uid)
            if d > MAX_WALK:
                break
            for nb in self.neighbours(pipes[uid]):
                nid = nb.UniqueId
                nd = d + nb.Location.Curve.Length
                if nid not in dist or nd < dist[nid]:
                    dist[nid], prev[nid], pipes[nid] = nd, uid, nb
                    heapq.heappush(heap, (nd, nid))
        return dist, prev, pipes, left

    def chain(self, hosts):
        """Ordered pipes of the run that holds all the host pipes, or None when they are not on
        one connected line."""
        hosts = dict((p.UniqueId, p) for p in hosts)
        uids = sorted(hosts)
        if len(uids) == 1:
            return [hosts[uids[0]]]
        dist, _, _, left = self._reach(hosts[uids[0]], uids)
        if left:
            return None
        a = max(uids, key=lambda u: dist[u])
        dist, prev, pipes, left = self._reach(hosts[a], uids)
        if left:
            return None
        b = max(uids, key=lambda u: dist[u])
        out = [b]
        while out[-1] != a:
            out.append(prev[out[-1]])
        if not set(uids) <= set(out):
            return None             # a branch: not one line
        return [pipes[u] for u in out]

    def _next(self, pipe, conn):
        """The pipe straight on after this pipe end: (pipe, its connector), or None."""
        el, c = pipe, conn
        for _ in range(12):             # fittings in a row (flange, valve, flange...)
            refs = _joined(c, el.Id)
            if len(refs) != 1:
                return None
            rc = refs[0]
            other = rc.Owner
            if hg.is_pipe(other, "pipe"):
                return other, rc
            if not _passes(other):
                return None
            outs = [o for o in _connectors(other) if o.Id != rc.Id]
            if len(outs) > 1:           # tee / cross: straight on only
                z = rc.CoordinateSystem.BasisZ
                outs = [o for o in outs if o.CoordinateSystem.BasisZ.DotProduct(z) < -0.95]
            if len(outs) != 1:
                return None
            el, c = other, outs[0]
        return None

    def straight_run(self, pipe):
        """Ordered horizontal pipes of the run through this pipe."""
        out = [pipe]
        seen = set([pipe.UniqueId])
        for side, start in enumerate([c for c in _connectors(pipe)
                                      if c.ConnectorType == DB.ConnectorType.End][:2]):
            cur, conn = pipe, start
            while True:
                step = self._next(cur, conn)
                if step is None or step[0].UniqueId in seen:
                    break
                cur, came = step
                line = hg.pipe_line(cur)
                if line is None or hg.is_vertical(line):
                    break
                seen.add(cur.UniqueId)
                if side == 0:
                    out.append(cur)
                else:
                    out.insert(0, cur)
                ends = [c for c in _connectors(cur)
                        if c.ConnectorType == DB.ConnectorType.End and c.Id != came.Id]
                if len(ends) != 1:
                    break
                conn = ends[0]
        return out


def runs_of(doc, stamps, visible, located=None):
    """stamps: [(support, stamp)] of the whole model; visible: set of int ids to start from; located: {int id: hg.locate() result} when known.
    Returns (runs, where, skipped, lost):
      runs    : [([ordered pipes], bus id or None)] with at least one visible support
      where   : {support int id: UniqueId of the pipe it is on now}
      skipped : [support int id] of visible supports whose bus cannot be followed
      lost    : [(ElementId, reason)] visible supports without a pipe"""
    net = Network()
    where, lost, skipped = {}, [], []
    buses, loose = {}, []
    for h, st in stamps:
        n = hg.id_int(h.Id)
        pipe, info = located[n] if located is not None else hg.locate(doc, h)
        if pipe is None:
            if n in visible:
                lost.append((h.Id, info))
            continue
        line = hg.pipe_line(pipe)
        if line is None or hg.is_vertical(line):
            continue                    # riser supports: not for Fix Spacing
        where[n] = pipe.UniqueId
        if st.get("path"):
            buses.setdefault(st["path"], []).append((n, pipe))
        else:
            loose.append((n, pipe))

    runs, covered = [], set()
    for pid in sorted(buses):
        items = buses[pid]
        seen_ids = [n for n, _ in items if n in visible]
        if not seen_ids:
            continue
        pipes = net.chain([p for _, p in items])
        if pipes is None:
            skipped.extend(seen_ids)
            continue
        covered.update(p.UniqueId for p in pipes)
        runs.append((pipes, pid))
    for n, pipe in loose:
        if n not in visible or pipe.UniqueId in covered:
            continue                    # on a bus above: that bus takes it
        pipes = net.straight_run(pipe)
        covered.update(p.UniqueId for p in pipes)
        runs.append((pipes, None))
    return runs, where, skipped, lost
