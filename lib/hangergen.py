# -*- coding: utf-8 -*-
"""Support Generator engine (no UI): place supports along pipes, ducts and cable trays, sized to
the run (and its insulation) and with the rod / post / arm reaching the slab, floor or wall.

Works with any support family through a "profile" that tells the tool which family
parameters to drive. See PROFILE FIELDS below.

All lengths inside this module are Revit internal feet unless the name ends in _mm.
Pipes and their levels / elevations / slopes / curves are 100% READ-ONLY references.
"""

import os
import io
import json
import math
import struct
import zlib

import clr
from System import Guid, Array
from System.Collections.Generic import List
from Autodesk.Revit import DB
from Autodesk.Revit.DB.ExtensibleStorage import (Schema, SchemaBuilder, Entity, AccessLevel)

import embed
import turncheck

MM_PER_FT = 304.8


def mm(value_mm):
    return float(value_mm) / MM_PER_FT


def to_mm(value_ft):
    return float(value_ft) * MM_PER_FT


def id_int(eid):
    """Integer value of an ElementId across Revit 2023-2025+."""
    if eid is None:
        return -1
    return int(eid.Value) if hasattr(eid, "Value") else int(eid.IntegerValue)


# ------------------------------------------------------------------
# PROFILE FIELDS (one profile per support family, saved as JSON)
#   family   : family name in the project
#   path     : .rfa file, used to load the family when it is not in the project
#   type     : type name to use ("" = first type)
#   origin   : where the family origin goes
#              "level"  -> on the pipe's level, under the pipe (geometry raised by p_center)
#              "bottom" -> under the pipe, at the bottom of the pipe / insulation
#              "center" -> on the pipe axis
#   p_size   : parameter that takes the pipe size (required)
#   size_is  : "diameter" or "radius"
#   p_center : parameter = height of the pipe axis above the origin ("" = none)
#   p_top    : parameter = height of the structure (slab / beam bottom) above the origin
#   p_ins    : parameter that takes the insulation thickness ("" = none)
#   rotate   : extra rotation in degrees (0 or 90) so the clamp sits across the pipe
#   top_extra_mm : added to p_top (for example an anchor that goes into the slab)
#   also_size    : more parameters that take the same pipe size
#   fixed_mm     : {parameter: mm} always set to this value (e.g. a two-pipe family used on one)
#   kind         : "pipe" (default), "duct" or "tray" - what the support carries
#   mount        : "ceiling", "floor", "wall" or "riser" (vertical pipe)
#   p_reach      : parameter = rod / post / arm length to the structure (measured and calibrated)
#   p_end        : parameter (may be a formula) = how far the support really reaches when p_reach is
#                  exactly the distance to the structure: no calibration, and a run closer than
#                  the family can go is reported
#   p_width      : parameter that takes the width of a rectangular duct / tray (or of a trapeze
#                  group); p_height the height. width_add_mm / height_add_mm are added to them.
#   size_add_mm  : added to the size that goes into p_size (e.g. a trapeze wider than the pipe)
#   size_plus_mm : {parameter: mm} = size + mm (e.g. a frame width that follows the pipe)
#   group        : True = one support can carry several runs side by side (trapeze)
#   riser_hang   : True = riser support hung from the slab (post beside the pipe, post_mm away)
#   cx/cy/cz_k, cx/cy/cz_mm : run centre from the origin, in family axes (k x half size + mm)
# ------------------------------------------------------------------
PROFILE_KEYS = ("family", "path", "type", "origin", "p_size", "size_is", "p_center",
                "p_top", "p_ins", "rotate", "top_extra_mm")

ASEC_SIGNATURE = ("Diameter", "CenterElevation", "AnchorElevation")


def asec_profile(family, path=u""):
    """Ready profile for the ASEC round clevis (origin on the level, clamp across family Y)."""
    return {"family": family, "path": path, "type": u"", "origin": "level",
            "p_size": u"Diameter", "size_is": "diameter", "p_center": u"CenterElevation",
            "p_top": u"AnchorElevation", "p_ins": u"", "rotate": 90,
            "top_extra_mm": embed.DEFAULT_MM}


def guess_profile(family, path, params):
    """Best guess of a profile from the family's length instance parameters.
    params: list of parameter names (length, instance, not formula-driven)."""
    names = list(params)
    if all(n in names for n in ASEC_SIGNATURE):
        return asec_profile(family, path)
    low = [(n, n.lower()) for n in names]

    def first(keys, exclude=()):
        for key in keys:
            for n, l in low:
                if key in l and n not in exclude:
                    return n
        return u""
    size = first(["inside diameter", "pipe diameter", "diameter", "dn", "size", "radius", "od"])
    top = first(["rod top", "anchor", "rod", "overall", "top", "height", "length"], exclude=[size])
    center = first(["centerelev", "center elev", "centre elev", "center", "centre"],
                   exclude=[size, top])
    ins = first(["insul"], exclude=[size, top, center])
    return {"family": family, "path": path, "type": u"",
            "origin": "level" if center else "bottom",
            "p_size": size, "size_is": "radius" if "radius" in size.lower() else "diameter",
            "p_center": center, "p_top": top, "p_ins": ins, "rotate": 0,
            "top_extra_mm": embed.DEFAULT_MM}


# ------------------------------------------------------------------
# Profile & calibration storage: %APPDATA%\pyRevit\IronTools\hanger_families.json
# (outside the extension folder, so updates never wipe it)
# ------------------------------------------------------------------
def _appdata_root():
    root = os.path.join(os.environ.get("APPDATA", u""), u"pyRevit", u"IronTools")
    if not os.path.isdir(root):
        try:
            os.makedirs(root)
        except Exception:
            pass
    return root


def _store_path():
    return os.path.join(_appdata_root(), u"hanger_families.json")


def _user_previews_dir():
    d = os.path.join(_appdata_root(), u"previews")
    if not os.path.isdir(d):
        try:
            os.makedirs(d)
        except Exception:
            pass
    return d


# Ready-made settings that ship with IronTools (lib/support_profiles.json). They hold only the
# parameter mapping, never a path: each user keeps the .rfa files in their own library folder,
# and a built-in profile is offered only when its family can be found. A few families also ship
# as .rfa in lib/support_families, so their cards show on any PC without a library folder.
_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
BUILTIN_FILE = os.path.join(_LIB_DIR, u"support_profiles.json")
BUILTIN_PREVIEWS_DIR = os.path.join(_LIB_DIR, u"support_previews")
BUILTIN_FAMILIES_DIR = os.path.join(_LIB_DIR, u"support_families")     # .rfa shipped with IronTools


def builtin_profiles():
    try:
        with io.open(BUILTIN_FILE, "r", encoding="utf-8") as fh:
            items = json.load(fh).get("profiles", [])
    except Exception:
        return []
    out = []
    for p in items:
        p = dict(p)
        p["builtin"] = True
        p["path"] = u""
        out.append(p)
    return out


def load_profiles():
    """Saved profiles of this PC plus the built-in ones (a saved profile of the same family wins)."""
    path = _store_path()
    data = None
    if os.path.isfile(path):
        try:
            with io.open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            data = None
    if not data or not isinstance(data, dict):
        data = {"profiles": [], "last": u"", "reach_cache": {}}
        save_profiles(data)
    if not isinstance(data.get("reach_cache"), dict):
        data["reach_cache"] = {}
    if embed.migrate(data):         # once: saved profiles go 40 mm into the structure
        try:
            save_profiles(data)
        except Exception:
            pass
    mine = set(p.get("family") for p in data.get("profiles", []))
    data["profiles"] = list(data.get("profiles", [])) + \
        [p for p in builtin_profiles() if p["family"] not in mine]
    return data


def is_builtin_family(family):
    """True for a family that ships with IronTools (support_profiles.json)."""
    return any(p["family"] == family for p in builtin_profiles())


def remove_profile(data, family):
    """Take a family this PC added (with + Add family) out of the tool: its settings and its
    saved picture. Built-in families cannot be removed. The family stays in the Revit project.
    Changes `data` in place and saves it. Returns True if it was removed."""
    if not family or is_builtin_family(family):
        return False
    before = len(data.get("profiles", []))
    data["profiles"][:] = [p for p in data.get("profiles", []) if p.get("family") != family]
    if len(data["profiles"]) == before:
        return False
    if data.get("last") == family:
        data["last"] = u""
    png = os.path.join(_user_previews_dir(), family + u".png")
    if os.path.isfile(png):
        try:
            os.remove(png)
        except Exception:
            pass
    save_profiles(data)
    return True


def save_profiles(data):
    """Save this PC's profiles and reach calibration cache (built-in profiles are not duplicated)."""
    keep = dict(data)
    keep["profiles"] = [p for p in data.get("profiles", []) if not p.get("builtin")]
    if not isinstance(keep.get("reach_cache"), dict):
        keep["reach_cache"] = {}
    with io.open(_store_path(), "w", encoding="utf-8") as fh:
        fh.write(u"{}".format(json.dumps(keep, indent=2, ensure_ascii=False)))


import re
_BACKUP_RFA = re.compile(r"\.\d{4}$")       # Revit backups: Family.0001.rfa


def _scan_rfa(folder, out):
    """Add {family name: .rfa path} of `folder` and its sub-folders to `out` (first one wins).
    Revit backup files are skipped."""
    if not folder or not os.path.isdir(folder):
        return
    for root, _dirs, files in os.walk(folder):
        for f in files:
            name, ext = os.path.splitext(f)
            if ext.lower() != u".rfa" or _BACKUP_RFA.search(name):
                continue
            out.setdefault(name, os.path.join(root, f))


def library_index(store, shipped=True):
    """{family name: .rfa path} of every family in the library folder and its sub-folders
    (e.g. PIPE, DUCT, CT), then the families that ship with IronTools (lib/support_families).
    A family of the same name in the library folder wins over the shipped one."""
    out = {}
    _scan_rfa((store or {}).get("library") or u"", out)
    if shipped:
        _scan_rfa(BUILTIN_FAMILIES_DIR, out)
    return out


def family_path(store, profile, index=None):
    """The .rfa of a profile: its own saved path, else the library folder (any sub-folder)."""
    own = profile.get("path") or u""
    if own and os.path.isfile(own):
        return own
    if index is None:
        index = library_index(store)
    return index.get(profile["family"], u"")


def library_families(store):
    """Family names (without .rfa) found in the library folder and its sub-folders
    (the families shipped with IronTools are not counted)."""
    return set(library_index(store, shipped=False).keys())


def invalidate_reach_cache(data, family_name):
    """Remove cached geometry reach calibration entries for `family_name` when settings change."""
    rc = data.get("reach_cache")
    if not isinstance(rc, dict):
        return
    prefix = u"{}|".format(family_name)
    for k in list(rc.keys()):
        if k.startswith(prefix):
            rc.pop(k, None)


def upsert_profile(data, profile):
    profile = dict(profile)
    profile.pop("builtin", None)        # an edited built-in profile becomes this PC's own
    data["profiles"] = [p for p in data.get("profiles", []) if p.get("family") != profile["family"]]
    data["profiles"].append(profile)
    data["last"] = profile["family"]
    invalidate_reach_cache(data, profile["family"])
    save_profiles(data)


# ------------------------------------------------------------------
# Support preview image extraction & caching (built-in + custom .rfa)
# ------------------------------------------------------------------
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_CFB_SIG = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _extract_valid_png(buf):
    """Find and CRC-verify an embedded PNG inside byte string `buf`, or return None."""
    idx = buf.find(_PNG_SIG)
    if idx < 0:
        return None
    pos = idx + 8
    n = len(buf)
    while pos + 12 <= n:
        length = struct.unpack(">I", buf[pos:pos + 4])[0]
        end_chunk = pos + 8 + length
        if end_chunk + 4 > n:
            return None
        ctype = buf[pos + 4:pos + 8]
        crc_expected = struct.unpack(">I", buf[end_chunk:end_chunk + 4])[0]
        crc_actual = zlib.crc32(buf[pos + 4:end_chunk]) & 0xffffffff
        if crc_actual != crc_expected:
            return None
        if ctype == b"IEND":
            return buf[idx:end_chunk + 4]
        pos = end_chunk + 4
    return None


def _read_cfb_preview_stream(data):
    """Read 'RevitPreview4.0' stream from an OLE Compound File (.rfa) in pure Python (< 5 ms)."""
    if len(data) < 512 or data[:8] != _CFB_SIG:
        return None
    try:
        sec_shift, mini_shift = struct.unpack_from("<HH", data, 30)
        sec_size = 1 << sec_shift
        mini_size = 1 << mini_shift
        first_dir = struct.unpack_from("<I", data, 48)[0]
        mini_cutoff = struct.unpack_from("<I", data, 56)[0]
        first_minifat, _ = struct.unpack_from("<II", data, 60)
        first_difat, num_difat = struct.unpack_from("<II", data, 68)
        difat = list(struct.unpack_from("<109I", data, 76))
        curr = first_difat
        per_sec = sec_size // 4
        fmt_sec = "<" + str(per_sec) + "I"
        for _ in range(num_difat):
            if curr >= 0xFFFFFFFC:
                break
            off = (curr + 1) * sec_size
            if off + sec_size > len(data):
                break
            vals = struct.unpack_from(fmt_sec, data, off)
            difat.extend(vals[:-1])
            curr = vals[-1]
        fat = []
        for s in difat:
            if s >= 0xFFFFFFFC:
                continue
            off = (s + 1) * sec_size
            if off + sec_size <= len(data):
                fat.extend(struct.unpack_from(fmt_sec, data, off))

        def read_chain(start_sec, max_len=None):
            chunks = []
            total = 0
            s = start_sec
            seen = set()
            while s < 0xFFFFFFFC and s not in seen and s < len(fat):
                seen.add(s)
                off = (s + 1) * sec_size
                chunk = data[off:off + sec_size]
                chunks.append(chunk)
                total += len(chunk)
                if max_len is not None and total >= max_len:
                    joined = b"".join(chunks)
                    return joined[:max_len]
                s = fat[s]
            joined = b"".join(chunks)
            return joined if max_len is None else joined[:max_len]

        dir_bytes = read_chain(first_dir)
        root_start, root_size = 0, 0
        found = None
        for off in range(0, len(dir_bytes), 128):
            entry = dir_bytes[off:off + 128]
            if len(entry) < 128:
                break
            nlen = struct.unpack_from("<H", entry, 64)[0]
            if nlen < 2 or nlen > 64:
                continue
            name = entry[:nlen - 2].decode("utf-16le", "ignore")
            etype = ord(entry[66]) if isinstance(entry[66], str) else entry[66]
            start_sec = struct.unpack_from("<I", entry, 116)[0]
            if sec_shift == 12:
                size = struct.unpack_from("<Q", entry, 120)[0]
            else:
                size = struct.unpack_from("<I", entry, 120)[0]
            if etype == 5:
                root_start, root_size = start_sec, size
            elif "preview" in name.lower():
                found = (start_sec, size)
        if not found:
            return None
        f_sec, f_size = found
        if f_size < mini_cutoff:
            mf_bytes = read_chain(first_minifat)
            if not mf_bytes:
                return None
            minifat = struct.unpack_from("<" + str(len(mf_bytes) // 4) + "I", mf_bytes)
            ministream = read_chain(root_start, root_size)
            chunks = []
            total = 0
            s = f_sec
            seen = set()
            while s < 0xFFFFFFFC and s not in seen and s < len(minifat):
                seen.add(s)
                off = s * mini_size
                chunk = ministream[off:off + mini_size]
                chunks.append(chunk)
                total += len(chunk)
                if total >= f_size:
                    break
                s = minifat[s]
            return b"".join(chunks)[:f_size]
        return read_chain(f_sec, f_size)
    except Exception:
        return None


def _style_png_for_dark_ui(png_bytes, out_path):
    """Convert white-background Revit preview PNG to transparent cool-steel strokes for dark UI."""
    try:
        import System
        clr.AddReference("System.Drawing")
        from System.IO import MemoryStream
        from System.Drawing import Bitmap, Color
        from System.Drawing.Imaging import ImageFormat
        raw_arr = System.Array[System.Byte]([System.Byte(b if isinstance(b, int) else ord(b)) for b in png_bytes])
        ms = MemoryStream(raw_arr)
        src = Bitmap(ms)
        w, h = src.Width, src.Height
        dst = Bitmap(w, h)
        for y in range(h):
            for x in range(w):
                c = src.GetPixel(x, y)
                if c.A < 10 or (c.R > 242 and c.G > 242 and c.B > 242):
                    dst.SetPixel(x, y, Color.Transparent)
                elif c.R < 55 and c.G < 55 and c.B < 55:
                    # Dark wireframe/silhouette -> crisp light cool-steel on dark card
                    dst.SetPixel(x, y, Color.FromArgb(c.A, 192, 204, 232))
                else:
                    dst.SetPixel(x, y, c)
        dst.Save(out_path, ImageFormat.Png)
        dst.Dispose()
        src.Dispose()
        ms.Dispose()
        return True
    except Exception:
        try:
            with open(out_path, "wb") as fh:
                fh.write(png_bytes)
            return True
        except Exception:
            return False


def extract_rfa_preview_png(rfa_path, out_path):
    """Extract embedded PNG preview from `.rfa` into `out_path` (< 5 ms, zero Revit API)."""
    if not rfa_path or not os.path.isfile(rfa_path):
        return False
    try:
        with open(rfa_path, "rb") as fh:
            raw = fh.read()
    except Exception:
        return False
    stream = _read_cfb_preview_stream(raw)
    png = _extract_valid_png(stream) if stream else None
    if png is None:
        png = _extract_valid_png(raw)
    if png is None:
        return False
    return _style_png_for_dark_ui(png, out_path)


def render_instance_preview_png(inst, out_path, px=256):
    """Render an isometric shaded 3D preview PNG directly from `inst` solids (transparent bg)."""
    try:
        clr.AddReference("System.Drawing")
        from System.Drawing import Bitmap, Graphics, Color, SolidBrush, Pen, PointF
        from System.Drawing.Drawing2D import SmoothingMode, PixelOffsetMode
        from System.Drawing.Imaging import ImageFormat
    except Exception:
        return False

    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    opt.IncludeNonVisibleObjects = False
    solids = []

    def walk(geo):
        if geo is None:
            return
        for g in geo:
            if isinstance(g, DB.GeometryInstance):
                walk(g.GetInstanceGeometry())
            elif isinstance(g, DB.Solid) and g.Volume > 1e-9:
                solids.append(g)
    try:
        for el in with_parts(inst):
            walk(el.get_Geometry(opt))
    except Exception:
        return False
    if not solids:
        return False

    yaw = math.radians(-38.0)
    pitch = math.radians(26.0)
    rx, ry, rz = math.cos(yaw), math.sin(yaw), 0.0
    fx = -math.sin(yaw) * math.cos(pitch)
    fy = math.cos(yaw) * math.cos(pitch)
    fz = -math.sin(pitch)
    ux = -math.sin(yaw) * math.sin(pitch)
    uy = math.cos(yaw) * math.sin(pitch)
    uz = math.cos(pitch)

    lx, ly, lz = 0.35, -0.55, 0.75
    llen = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / llen, ly / llen, lz / llen

    tris = []
    umin = vmin = 1e9
    umax = vmax = -1e9

    for s in solids:
        for face in s.Faces:
            try:
                mesh = face.Triangulate(0.6)
            except Exception:
                continue
            n_tri = mesh.NumTriangles
            for ti in range(n_tri):
                tri = mesh.get_Triangle(ti)
                p0, p1, p2 = tri.get_Vertex(0), tri.get_Vertex(1), tri.get_Vertex(2)
                n = (p1 - p0).CrossProduct(p2 - p0)
                nlen = n.GetLength()
                if nlen < 1e-12:
                    continue
                nx, ny, nz = n.X / nlen, n.Y / nlen, n.Z / nlen
                ndotv = -(nx * fx + ny * fy + nz * fz)
                if ndotv < -0.05:
                    continue
                u0 = p0.X * rx + p0.Y * ry + p0.Z * rz
                v0 = p0.X * ux + p0.Y * uy + p0.Z * uz
                d0 = p0.X * fx + p0.Y * fy + p0.Z * fz
                u1 = p1.X * rx + p1.Y * ry + p1.Z * rz
                v1 = p1.X * ux + p1.Y * uy + p1.Z * uz
                d1 = p1.X * fx + p1.Y * fy + p1.Z * fz
                u2 = p2.X * rx + p2.Y * ry + p2.Z * rz
                v2 = p2.X * ux + p2.Y * uy + p2.Z * uz
                d2 = p2.X * fx + p2.Y * fy + p2.Z * fz
                for u, v in ((u0, v0), (u1, v1), (u2, v2)):
                    if u < umin:
                        umin = u
                    if u > umax:
                        umax = u
                    if v < vmin:
                        vmin = v
                    if v > vmax:
                        vmax = v
                diff = max(0.0, nx * lx + ny * ly + nz * lz)
                rim = max(0.0, ndotv)
                shade = min(1.0, 0.28 + 0.56 * diff + 0.20 * (rim ** 2))
                tris.append(((d0 + d1 + d2) / 3.0, u0, v0, u1, v1, u2, v2, shade))

    if not tris:
        return False

    tris.sort(key=lambda x: -x[0])
    du = max(umax - umin, 1e-6)
    dv = max(vmax - vmin, 1e-6)
    pad = px * 0.10
    scale = min((px - 2 * pad) / du, (px - 2 * pad) / dv)
    uc = (umin + umax) * 0.5
    vc = (vmin + vmax) * 0.5

    bmp = Bitmap(px, px)
    g = Graphics.FromImage(bmp)
    g.SmoothingMode = SmoothingMode.AntiAlias
    g.PixelOffsetMode = PixelOffsetMode.HighQuality
    g.Clear(Color.Transparent)

    pen_cache = {}
    brush_cache = {}
    for _, u0, v0, u1, v1, u2, v2, sh in tris:
        r = int(min(255, 82 + 160 * sh))
        gr = int(min(255, 96 + 152 * sh))
        b = int(min(255, 138 + 117 * sh))
        key = (r // 2, gr // 2, b // 2)
        br = brush_cache.get(key)
        if br is None:
            col = Color.FromArgb(255, r, gr, b)
            br = SolidBrush(col)
            brush_cache[key] = br
            pen_cache[key] = Pen(col, 0.8)
        pts = Array[PointF]([
            PointF(float(px * 0.5 + (u0 - uc) * scale), float(px * 0.5 - (v0 - vc) * scale)),
            PointF(float(px * 0.5 + (u1 - uc) * scale), float(px * 0.5 - (v1 - vc) * scale)),
            PointF(float(px * 0.5 + (u2 - uc) * scale), float(px * 0.5 - (v2 - vc) * scale)),
        ])
        g.FillPolygon(br, pts)
        g.DrawPolygon(pen_cache[key], pts)

    for br in brush_cache.values():
        br.Dispose()
    for pn in pen_cache.values():
        pn.Dispose()
    g.Dispose()
    bmp.Save(out_path, ImageFormat.Png)
    bmp.Dispose()
    return True


def preview_for_profile(store, profile, doc=None, index=None):
    """Return path to a PNG thumbnail for `profile` (or u'' if unavailable): a picture with the
    same name next to the .rfa in the library wins, then the shipped one, then a cached one."""
    fam_name = (profile or {}).get("family") or u""
    if not fam_name:
        return u""
    rfa = family_path(store, profile, index)
    if rfa:
        beside = os.path.splitext(rfa)[0] + u".png"
        if os.path.isfile(beside):
            return beside
    builtin_png = os.path.join(BUILTIN_PREVIEWS_DIR, fam_name + u".png")
    if os.path.isfile(builtin_png):
        return builtin_png
    user_png = os.path.join(_user_previews_dir(), fam_name + u".png")
    if os.path.isfile(user_png):
        return user_png
    if rfa and extract_rfa_preview_png(rfa, user_png):
        return user_png
    if doc is not None:
        try:
            clr.AddReference("System.Drawing")
            from System.Drawing import Size
            from System.Drawing.Imaging import ImageFormat
            from System.IO import MemoryStream
            fam = find_family(doc, fam_name)
            sym = family_symbol(doc, fam, profile.get("type") or u"") if fam else None
            bmp = sym.GetPreviewImage(Size(256, 256)) if sym else None
            if bmp is not None:
                ms = MemoryStream()
                bmp.Save(ms, ImageFormat.Png)
                bmp.Dispose()
                raw_bytes = bytes(bytearray(ms.ToArray()))
                ms.Dispose()
                if _style_png_for_dark_ui(raw_bytes, user_png):
                    return user_png
        except Exception:
            pass
    return u""


# ------------------------------------------------------------------
# Family helpers
# ------------------------------------------------------------------
def find_family(doc, name):
    for fam in DB.FilteredElementCollector(doc).OfClass(DB.Family):
        if fam.Name == name:
            return fam
    return None


def load_family(doc, path):
    """Load an .rfa (inside an open transaction). Returns the Family or None."""
    ref = clr.Reference[DB.Family]()
    loaded = doc.LoadFamily(path, ref)
    if loaded and ref.Value is not None:
        return ref.Value
    name = os.path.splitext(os.path.basename(path))[0]
    return find_family(doc, name)


def family_symbol(doc, family, type_name=u""):
    syms = [doc.GetElement(i) for i in family.GetFamilySymbolIds()]
    syms = [s for s in syms if s is not None]
    if not syms:
        return None
    if type_name:
        for s in syms:
            if DB.Element.Name.GetValue(s) == type_name:
                return s
    return syms[0]


def keep_one_type(doc, family, keep):
    """Delete the family's other types that nothing uses, so only the support type is left.
    Inside an open transaction. Returns how many types were removed."""
    removed = 0
    for sid in list(family.GetFamilySymbolIds()):
        if sid == keep.Id:
            continue
        used = DB.FilteredElementCollector(doc).OfClass(DB.FamilyInstance) \
            .WherePasses(DB.FamilyInstanceFilter(doc, sid)).GetElementCount()
        if used:
            continue
        try:
            doc.Delete(sid)
            removed += 1
        except Exception:
            pass
    return removed


# A support takes the category of what it carries: pipe supports are Pipe Accessories, duct
# supports Duct Accessories. Cable tray supports keep their own category (Revit has no
# cable tray accessory category), so trays are left out.
KIND_CATEGORY = {"pipe": DB.BuiltInCategory.OST_PipeAccessory,
                 "duct": DB.BuiltInCategory.OST_DuctAccessory}
# Only these categories are switched; a family made on purpose in another category stays.
_SWITCHABLE_CATS = (DB.BuiltInCategory.OST_GenericModel,
                    DB.BuiltInCategory.OST_PipeAccessory,
                    DB.BuiltInCategory.OST_DuctAccessory)


class _ReloadFamily(DB.IFamilyLoadOptions):
    """Reload over the family in the project; keep the project's type values and nested families."""
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = False
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source.Value = DB.FamilySource.Project
        overwriteParameterValues.Value = False
        return True


def support_category_needed(family, kind):
    """The BuiltInCategory this support family should be switched to, or None if it is fine."""
    target = KIND_CATEGORY.get(kind)
    cat = getattr(family, "FamilyCategory", None)
    if target is None or cat is None:
        return None
    cid = id_int(cat.Id)
    if cid == int(target):
        return None
    if cid not in [int(c) for c in _SWITCHABLE_CATS]:
        return None
    return target


def set_support_category(doc, family, target):
    """Switch a loaded family to `target` (Pipe / Duct Accessories) and reload it.
    Must be called with NO transaction open (uses EditFamily). Returns the reloaded Family or None."""
    name = family.Name
    fdoc = doc.EditFamily(family)
    try:
        t = DB.Transaction(fdoc, "Support category")
        t.Start()
        try:
            fdoc.OwnerFamily.FamilyCategory = DB.Category.GetCategory(fdoc, target)
            t.Commit()
        except Exception:
            t.RollBack()
            raise
        fdoc.LoadFamily(doc, _ReloadFamily())
    finally:
        fdoc.Close(False)
    return find_family(doc, name)


def family_length_params(doc, family):
    """Names of the length instance parameters that can be set (no formula), read from the family.
    Must be called with NO transaction open (uses EditFamily)."""
    fdoc = doc.EditFamily(family)
    names = []
    try:
        for p in fdoc.FamilyManager.Parameters:
            try:
                is_len = p.Definition.GetDataType() == DB.SpecTypeId.Length
            except Exception:
                is_len = False
            if is_len and p.IsInstance and not p.Formula and not p.IsReporting:
                names.append(p.Definition.Name)
    finally:
        fdoc.Close(False)
    return sorted(names)


# ------------------------------------------------------------------
# Pipe helpers (100% READ-ONLY)
# ------------------------------------------------------------------
# The tool supports three kinds of straight runs. In this module a "pipe" means any of them
# (the names stayed from when it did pipes only): pipe, duct (round or rectangular) and cable tray.
RUN_CATS = {"pipe": DB.BuiltInCategory.OST_PipeCurves,
            "duct": DB.BuiltInCategory.OST_DuctCurves,
            "tray": DB.BuiltInCategory.OST_CableTray}
KINDS = ("pipe", "duct", "tray")
KIND_LABEL = {"pipe": u"pipe", "duct": u"duct", "tray": u"cable tray"}


def kind_of(el):
    """'pipe', 'duct' or 'tray' for a run element, else None."""
    try:
        cid = id_int(el.Category.Id)
    except Exception:
        return None
    for k, bic in RUN_CATS.items():
        if cid == int(bic):
            return k
    return None


def profile_kind(profile):
    k = (profile or {}).get("kind") or "pipe"
    return k if k in KINDS else "pipe"


def run_filter(kind=None):
    """Category filter for the runs of one kind (or all kinds)."""
    cats = [RUN_CATS[kind]] if kind in RUN_CATS else [RUN_CATS[k] for k in KINDS]
    return DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](cats))


def is_pipe(el, kind=None):
    """A straight-capable run (pipe, duct or cable tray; only `kind` when given)."""
    if el is None or not isinstance(getattr(el, "Location", None), DB.LocationCurve):
        return False
    k = kind_of(el)
    return k is not None and (kind is None or k == kind)


def pipe_line(pipe):
    curve = pipe.Location.Curve
    return curve if isinstance(curve, DB.Line) else None


def is_vertical(line, limit_deg=45.0):
    d = line.Direction
    return abs(d.Z) > math.sin(math.radians(limit_deg))


def _len_param(el, bip):
    try:
        p = el.get_Parameter(bip)
        if p is not None and p.HasValue and p.AsDouble() > 1e-9:
            return p.AsDouble()
    except Exception:
        pass
    return None


def is_round(el):
    """Round pipe / round duct (cable trays and rectangular or oval ducts are not)."""
    k = kind_of(el)
    if k == "pipe":
        return True
    if k == "duct":
        return _len_param(el, DB.BuiltInParameter.RBS_CURVE_DIAMETER_PARAM) is not None
    return False


def outer_size(el):
    """(width across, height) of the run without insulation, in feet."""
    k = kind_of(el)
    if k == "duct":
        d = _len_param(el, DB.BuiltInParameter.RBS_CURVE_DIAMETER_PARAM)
        if d is not None:
            return d, d
        w = _len_param(el, DB.BuiltInParameter.RBS_CURVE_WIDTH_PARAM) or mm(300)
        h = _len_param(el, DB.BuiltInParameter.RBS_CURVE_HEIGHT_PARAM) or w
        return w, h
    if k == "tray":
        w = _len_param(el, DB.BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM) or mm(300)
        h = _len_param(el, DB.BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM) or mm(100)
        return w, h
    d = _len_param(el, DB.BuiltInParameter.RBS_PIPE_OUTER_DIAMETER) or \
        _len_param(el, DB.BuiltInParameter.RBS_PIPE_DIAMETER_PARAM) or mm(50)
    return d, d


def outer_diameter(pipe):
    """Pipe outside diameter; for ducts and trays the height (what matters above / below)."""
    return outer_size(pipe)[1]


def nominal_diameter(pipe):
    p = _len_param(pipe, DB.BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
    return p if p is not None else outer_diameter(pipe)


def size_text(el):
    w, h = outer_size(el)
    if is_round(el):
        return u"{:g}".format(round(to_mm(w), 1))
    return u"{:g}x{:g}".format(round(to_mm(w), 1), round(to_mm(h), 1))


def insulation(pipe):
    p = pipe.get_Parameter(DB.BuiltInParameter.RBS_REFERENCE_INSULATION_THICKNESS)
    try:
        return p.AsDouble() if p and p.HasValue else 0.0
    except Exception:
        return 0.0


def _end_has_fitting(pipe, end_index):
    """True when `pipe` end `end_index` (0 or 1) connects to another element (fitting, valve, etc.)."""
    line = pipe_line(pipe)
    if line is None:
        return False
    pt = line.GetEndPoint(end_index)
    try:
        conns = pipe.ConnectorManager.Connectors
    except Exception:
        return False
    for c in conns:
        try:
            if (c.Origin - pt).GetLength() > mm(10):
                continue
            if not c.IsConnected:
                continue
            for rc in c.AllRefs:
                if rc.Owner is not None and rc.Owner.Id != pipe.Id \
                        and rc.ConnectorType != DB.ConnectorType.Logical:
                    return True
        except Exception:
            pass
    return False


# Typical maximum support spacing for steel pipe (MSS SP-58 / SP-69, water service).
# (largest nominal size in mm, spacing in mm)
SPACING_BY_SIZE = [(25, 2100), (50, 3000), (80, 3700), (100, 4300), (150, 5200),
                   (200, 5800), (99999, 6400)]


def spacing_for(pipe):
    if kind_of(pipe) != "pipe":
        return mm(3000)         # ducts / trays: common maximum hanger spacing
    dn = to_mm(nominal_diameter(pipe))
    for limit, spacing in SPACING_BY_SIZE:
        if dn <= limit + 0.5:
            return mm(spacing)
    return mm(SPACING_BY_SIZE[-1][1])


def stations(length, edge, spacing):
    """Distances along a segment: first and last at `edge` from the ends, the rest evenly
    spread with no gap bigger than `spacing`. Short segments get one support in the middle."""
    if length <= 0:
        return []
    if length <= 2 * edge + mm(1):
        return [length / 2.0]
    usable = length - 2 * edge
    spaces = max(1, int(math.ceil(usable / spacing - 1e-9)))
    step = usable / spaces
    return [edge + i * step for i in range(spaces + 1)]


# ------------------------------------------------------------------
# Tight BoundingBox + Structure finder (host model + relevant links)
# ------------------------------------------------------------------
_STRUCT_LINK_CATS = [
    DB.BuiltInCategory.OST_Floors,
    DB.BuiltInCategory.OST_Roofs,
    DB.BuiltInCategory.OST_StructuralFraming,
    DB.BuiltInCategory.OST_StructuralColumns,
    DB.BuiltInCategory.OST_StructuralFoundation,
    DB.BuiltInCategory.OST_Walls,
]


def compute_work_bbox(items, pad_xy=mm(3000), pad_z=mm(6500)):
    """Tight 3D BoundingBoxXYZ around pipes, `(pipe, dist)` spots, supports, or XYZ points."""
    if not items:
        return None
    pts = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, DB.XYZ):
            pts.append(item)
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            pipe, dist = item[0], item[1]
            line = pipe_line(pipe) if is_pipe(pipe) else None
            if line is not None:
                pts.append(line.GetEndPoint(0) + line.Direction * float(dist))
        else:
            line = pipe_line(item) if is_pipe(item) else None
            if line is not None:
                pts.append(line.GetEndPoint(0))
                pts.append(line.GetEndPoint(1))
            else:
                loc = getattr(item, "Location", None)
                if isinstance(loc, DB.LocationPoint) and loc.Point is not None:
                    pts.append(loc.Point)
                else:
                    bb = item.get_BoundingBox(None)
                    if bb is not None:
                        pts.append(bb.Min)
                        pts.append(bb.Max)
    if not pts:
        return None
    xmin = min(p.X for p in pts) - pad_xy
    ymin = min(p.Y for p in pts) - pad_xy
    zmin = min(p.Z for p in pts) - pad_z
    xmax = max(p.X for p in pts) + pad_xy
    ymax = max(p.Y for p in pts) + pad_xy
    zmax = max(p.Z for p in pts) + pad_z
    sbox = DB.BoundingBoxXYZ()
    sbox.Min = DB.XYZ(xmin, ymin, zmin)
    sbox.Max = DB.XYZ(xmax, ymax, zmax)
    return sbox


def _transformed_outline(bbox, inv_transform):
    """Axis-aligned Outline in link coordinates enclosing all 8 corners of `bbox`."""
    lo, hi = bbox.Min, bbox.Max
    corners = [
        DB.XYZ(x, y, z)
        for x in (lo.X, hi.X)
        for y in (lo.Y, hi.Y)
        for z in (lo.Z, hi.Z)
    ]
    if inv_transform is not None:
        corners = [inv_transform.OfPoint(c) for c in corners]
    return DB.Outline(
        DB.XYZ(min(c.X for c in corners), min(c.Y for c in corners), min(c.Z for c in corners)),
        DB.XYZ(max(c.X for c in corners), max(c.Y for c in corners), max(c.Z for c in corners)),
    )


def _link_has_structure(link_inst, bbox=None, cats=None):
    """True when `link_inst` is loaded and contains structural/architectural elements (or the
    given `cats`) in `bbox`."""
    ld = link_inst.GetLinkDocument()
    if ld is None:
        return False
    flt = DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](cats or _STRUCT_LINK_CATS))
    col = DB.FilteredElementCollector(ld).WherePasses(flt).WhereElementIsNotElementType()
    if bbox is not None:
        try:
            inv = link_inst.GetTotalTransform().Inverse
            col = col.WherePasses(DB.BoundingBoxIntersectsFilter(_transformed_outline(bbox, inv)))
        except Exception:
            pass
    try:
        return col.FirstElementId() != DB.ElementId.InvalidElementId
    except Exception:
        return True


def _read_zone(d, inv, flt, bbox):
    """[(x0, y0, z0, x1, y1, z1, element), ...] of the elements of `d` in the work zone, in the
    coordinates of `d`. Read once per run: asking a big link again for every support is slow."""
    col = DB.FilteredElementCollector(d).WherePasses(flt).WhereElementIsNotElementType()
    if bbox is not None:
        col = col.WherePasses(DB.BoundingBoxIntersectsFilter(_transformed_outline(bbox, inv)))
    out = []
    for el in col:
        b = el.get_BoundingBox(None)
        if b is not None and _is_live(el):
            out.append((b.Min.X, b.Min.Y, b.Min.Z, b.Max.X, b.Max.Y, b.Max.Z, el))
    return out


def _touching(items, lo, hi):
    """Elements of a _read_zone list whose box touches the box lo - hi."""
    ax, ay, az, bx, by, bz = lo.X, lo.Y, lo.Z, hi.X, hi.Y, hi.Z
    return [i[6] for i in items if i[0] <= bx and i[3] >= ax and i[1] <= by and i[4] >= ay
            and i[2] <= bz and i[5] >= az]


_CONCRETE_WORDS = (u"concrete", u"beton", u"béton", u"خرسان")


def _is_concrete_material(mat):
    if mat is None:
        return False
    try:
        if (mat.MaterialClass or u"").lower() == u"concrete":
            return True
    except Exception:
        pass
    name = (mat.Name or u"").lower()
    return any(w in name for w in _CONCRETE_WORDS)


def is_structural_concrete(el, d):
    """True for concrete you can hang from: a concrete slab / roof (structural floor, or a
    concrete layer whose function is Structure) or a concrete beam / foundation.
    Finish floors, screeds and steel joists / beams are ignored.
    `d` is the document that owns `el` (the link document for linked elements)."""
    try:
        cat = id_int(el.Category.Id)
    except Exception:
        return False
    framing = (int(DB.BuiltInCategory.OST_StructuralFraming), int(DB.BuiltInCategory.OST_StructuralFoundation))
    if cat in framing:
        try:
            smt = el.StructuralMaterialType
            if smt in (DB.Structure.StructuralMaterialType.Concrete,
                       DB.Structure.StructuralMaterialType.PrecastConcrete):
                return True
            if smt in (DB.Structure.StructuralMaterialType.Steel, DB.Structure.StructuralMaterialType.Wood):
                return False
        except Exception:
            pass
        return any(_is_concrete_material(d.GetElement(m)) for m in el.GetMaterialIds(False))

    # floors / roofs: look at the layers of the type
    cs = None
    try:
        cs = d.GetElement(el.GetTypeId()).GetCompoundStructure()
    except Exception:
        cs = None
    if cs is not None:
        for layer in cs.GetLayers():
            if layer.Function == DB.MaterialFunctionAssignment.Structure and \
                    _is_concrete_material(d.GetElement(layer.MaterialId)):
                return True
    try:
        p = el.get_Parameter(DB.BuiltInParameter.FLOOR_PARAM_IS_STRUCTURAL)
        structural = p is not None and p.AsInteger() == 1
    except Exception:
        structural = False
    if structural or cs is None:
        # structural slab, or an in-place / family slab without layers
        return any(_is_concrete_material(d.GetElement(m)) for m in el.GetMaterialIds(False))
    return False


def _is_live(el):
    """Not demolished and not in a secondary design option."""
    try:
        if el.DemolishedPhaseId != DB.ElementId.InvalidElementId:
            return False
    except Exception:
        pass
    try:
        return el.DesignOption is None or el.DesignOption.IsPrimary
    except Exception:
        return True


def _mesh_hits(mesh, o, d):
    """Distances along the ray (o, d) to the triangles of a mesh (IFC / imported structure)."""
    out = []
    for i in range(mesh.NumTriangles):
        tri = mesh.get_Triangle(i)
        a = tri.get_Vertex(0)
        e1, e2 = tri.get_Vertex(1) - a, tri.get_Vertex(2) - a
        h = d.CrossProduct(e2)
        det = e1.DotProduct(h)
        if abs(det) < 1e-12:
            continue
        s = o - a
        u = s.DotProduct(h) / det
        if u < -1e-9 or u > 1 + 1e-9:
            continue
        q = s.CrossProduct(e1)
        v = d.DotProduct(q) / det
        if v < -1e-9 or u + v > 1 + 1e-9:
            continue
        out.append(e2.DotProduct(q) / det)
    return out


class StructureFinder(object):
    """Finds the concrete above, the floor below and the wall beside a point, in this model and
    in loaded links. It shoots a line through the real solids of the few elements around it, so
    it needs no 3D view and no transaction (a temporary 3D view takes 15 s+ in big models)."""

    def __init__(self, doc, bbox=None, use_floors=True, use_beams=True, use_links=True,
                 max_up=mm(6000)):
        B = DB.BuiltInCategory
        slabs = [B.OST_Floors, B.OST_Roofs, B.OST_StructuralFoundation]
        self._above = self._filter((slabs if use_floors else []) +
                                   ([B.OST_StructuralFraming] if use_beams else []))
        self._floors = self._filter(slabs)
        self._walls = self._filter([B.OST_Walls])
        self.max_up = max_up
        self.bbox = bbox
        self._zone = {}         # (link id, filter) -> elements in the work zone
        self.sources = [(doc, None, 0)]         # (document, model -> link transform, link id)
        if use_links:
            for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
                if _link_has_structure(li, bbox):
                    self.sources.append((li.GetLinkDocument(), li.GetTotalTransform().Inverse,
                                         id_int(li.Id)))
        self.opt = DB.Options()
        self.opt.DetailLevel = DB.ViewDetailLevel.Fine
        self._shapes = {}       # (link id, element id) -> [solids and meshes]
        self._concrete = {}     # (link id, element id) -> concrete?

    @staticmethod
    def _filter(cats):
        return DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](cats))

    def _geometry(self, key, el):
        out = self._shapes.get(key)
        if out is None:
            out = []

            def walk(geo):
                for g in geo or []:
                    if isinstance(g, DB.GeometryInstance):
                        walk(g.GetInstanceGeometry())
                    elif isinstance(g, DB.Mesh) or (isinstance(g, DB.Solid) and g.Faces.Size):
                        out.append(g)
            try:
                walk(el.get_Geometry(self.opt))
            except Exception:
                pass
            self._shapes[key] = out
        return out

    @staticmethod
    def _surfaces(shape, o, d, line):
        """Distances from `o` along `d` to every surface of a solid / mesh."""
        if isinstance(shape, DB.Mesh):
            return _mesh_hits(shape, o, d)
        out = []
        try:
            cut = shape.IntersectWithCurve(line, DB.SolidCurveIntersectionOptions())
            for i in range(cut.SegmentCount):
                seg = cut.GetCurveSegment(i)
                out += [(seg.GetEndPoint(k) - o).DotProduct(d) for k in (0, 1)]
        except Exception:               # a solid Revit cannot cut: try its faces
            for face in shape.Faces:
                res = clr.Reference[DB.IntersectionResultArray]()
                if face.Intersect(line, res) == DB.SetComparisonResult.Overlap and res.Value:
                    out += [(r.XYZPoint - o).DotProduct(d) for r in res.Value]
        return [x for x in out if x < line.Length - 1e-7]      # the far end of the line is no surface

    def _shoot(self, flt, point, direction, limit, concrete=False):
        """Distance from `point` to the first matching surface in `direction`, or None."""
        best = None
        e = mm(1)
        for d, inv, link_id in self.sources:
            o = point if inv is None else inv.OfPoint(point)
            v = direction if inv is None else inv.OfVector(direction)
            end = o + v * (limit + mm(1))
            line = DB.Line.CreateBound(o, end)
            zone = self._zone.get((link_id, flt))
            if zone is None:
                zone = self._zone[(link_id, flt)] = _read_zone(d, inv, flt, self.bbox)
            lo = DB.XYZ(min(o.X, end.X) - e, min(o.Y, end.Y) - e, min(o.Z, end.Z) - e)
            hi = DB.XYZ(max(o.X, end.X) + e, max(o.Y, end.Y) + e, max(o.Z, end.Z) + e)
            for el in _touching(zone, lo, hi):
                key = (link_id, id_int(el.Id))
                if concrete:
                    if key not in self._concrete:
                        self._concrete[key] = is_structural_concrete(el, d)
                    if not self._concrete[key]:
                        continue
                for shape in self._geometry(key, el):
                    for x in self._surfaces(shape, o, v, line):
                        if 1e-6 < x <= limit and (best is None or x < best):
                            best = x
        return best

    def above(self, point):
        """Z of the concrete soffit above `point`, or None."""
        x = self._shoot(self._above, point, DB.XYZ.BasisZ, self.max_up, concrete=True)
        return None if x is None else point.Z + x

    def below(self, point, limit=mm(6000)):
        """Z of the first floor / slab / foundation surface under `point` (finish floors count:
        a post must stand on top of whatever is there), or None."""
        x = self._shoot(self._floors, point, DB.XYZ.BasisZ.Negate(), limit)
        return None if x is None else point.Z - x

    def wall(self, point, direction, limit=mm(2000)):
        """Distance from `point` to the first wall face in `direction` (host or links), or None."""
        return self._shoot(self._walls, point, direction, limit)

# ------------------------------------------------------------------
# Support record (extensible storage: which pipe + where along it)
# ------------------------------------------------------------------
_SCHEMA_GUID = Guid("6b1f6c1e-7d2a-4a8e-9a43-2f5f0c9e7a11")


def _schema():
    sch = Schema.Lookup(_SCHEMA_GUID)
    if sch is not None:
        return sch
    sb = SchemaBuilder(_SCHEMA_GUID)
    sb.SetSchemaName("IronToolsHanger")
    sb.SetVendorId("IRONTOOLS")
    sb.SetReadAccessLevel(AccessLevel.Public)
    sb.SetWriteAccessLevel(AccessLevel.Public)
    sb.AddSimpleField("Data", str)
    return sb.Finish()


def pipe_center_z(pipe, dist):
    line = pipe_line(pipe)
    return (line.GetEndPoint(0) + line.Direction * dist).Z


def group_partners(doc, lead, dist, uids):
    """The other runs of a multi-run trapeze (saved UniqueIds) at the support's spot:
    [(run, dist along it), ...]. Runs that were deleted or no longer pass there are dropped."""
    if not uids:
        return []
    line = pipe_line(lead)
    if line is None:
        return []
    c = line.GetEndPoint(0) + line.Direction * dist
    out = []
    for uid in uids:
        run = doc.GetElement(uid)
        res = _cross_point(run, c, line.Direction)
        if res is not None:
            out.append((run, res[0]))
    return out


def _cross_point(run, c, lead_dir, max_side=mm(3000), max_angle_deg=5.0):
    """Where a run that lies beside a lead run (parallel, within `max_side`) crosses the line
    across the lead run at point `c`. Returns (dist along run, sideways offset) or None."""
    rl = pipe_line(run) if is_pipe(run) else None
    if rl is None or is_vertical(rl):
        return None
    u, v = _flat(lead_dir), _flat(rl.Direction)
    if u is None or v is None or abs(u.DotProduct(v)) < math.cos(math.radians(max_angle_deg)):
        return None
    a = rl.GetEndPoint(0)
    flat_len = DB.XYZ(rl.Direction.X, rl.Direction.Y, 0).DotProduct(v)
    along = DB.XYZ(c.X - a.X, c.Y - a.Y, 0).DotProduct(v) / max(flat_len, 1e-9)
    if along < -mm(5) or along > rl.Length + mm(5):
        return None
    p = a + rl.Direction * min(max(along, 0.0), rl.Length)
    side = DB.XYZ(p.X - c.X, p.Y - c.Y, 0).GetLength()
    if side > max_side:
        return None
    return min(max(along, 0.0), rl.Length), side


FLAG_KEYS = ("path", "lock", "review", "clashed")     # kept by stamp() when a support is moved / adjusted


def stamp(hanger, pipe, dist, center_z=None, partners=None, path=None, embed_mm=0.0):
    """Remember on the support which pipe it belongs to and how far along it is
    (and, for a multi-run trapeze, the other runs it carries). The flags `path` (bus id),
    `lock` (moved by hand, keep its place), `review` (added / clash) and `clashed` (Review Supports
    saw a clash, waits for Lock) of an older stamp are kept; `path` overrides the bus id when
    given. `embed_mm`: how far it was put into the structure (0 = not, a 1 mm gap was kept)."""
    try:
        old = read_stamp(hanger) or {}
        sch = _schema()
        ent = Entity(sch)
        line = pipe_line(pipe)
        c = line.GetEndPoint(0) + line.Direction * dist
        data = {"pipe": pipe.UniqueId, "d": round(dist, 6), "len": round(line.Length, 6),
                "x": round(c.X, 6), "y": round(c.Y, 6)}
        if kind_of(pipe) != "pipe":
            data["kind"] = kind_of(pipe)
        if partners:
            data["group"] = [r.UniqueId for r, _ in partners]
        if center_z is not None:
            data["z"] = round(center_z, 6)
        if embed_mm:
            data["embed"] = round(embed_mm, 1)
        for key in FLAG_KEYS:
            if key in old:
                data[key] = old[key]
        if path:
            data["path"] = path
        ent.Set[str]("Data", json.dumps(data))
        hanger.SetEntity(ent)
    except Exception:
        pass


def set_flags(hanger, **flags):
    """Rewrite the stamp of a support with the given keys (a value of None removes the key).
    Inside an open transaction. Returns False when the support has no stamp."""
    data = read_stamp(hanger)
    if data is None:
        return False
    for key, value in flags.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    try:
        ent = Entity(_schema())
        ent.Set[str]("Data", json.dumps(data))
        hanger.SetEntity(ent)
        return True
    except Exception:
        return False


def read_stamp(el):
    """The stamp dict of a support placed by this tool, or None."""
    sch = Schema.Lookup(_SCHEMA_GUID)
    if sch is None or el is None:
        return None
    try:
        ent = el.GetEntity(sch)
        if not ent.IsValid():
            return None
        return json.loads(ent.Get[str]("Data"))
    except Exception:
        return None


def all_hangers(doc):
    """Every support in the model placed by this tool."""
    if Schema.Lookup(_SCHEMA_GUID) is None:
        return []
    flt = DB.ExtensibleStorage.ExtensibleStorageFilter(_SCHEMA_GUID)
    return [el for el in DB.FilteredElementCollector(doc).WherePasses(flt).WhereElementIsNotElementType()
            if isinstance(el, DB.FamilyInstance)]


def existing_stations(doc):
    """{pipe UniqueId: [distances]} for the supports this tool placed before."""
    out = {}
    for el in all_hangers(doc):
        data = read_stamp(el)
        if data:
            out.setdefault(data.get("pipe"), []).append(float(data.get("d", 0)))
    return out


def _saved_dist(pipe, data):
    """The saved distance along the pipe, or None when the pipe changed length since (then the
    distance no longer points at the same place)."""
    line = pipe_line(pipe) if is_pipe(pipe) else None
    if line is None or "d" not in data:
        return None
    d = float(data["d"])
    if d < 0 or d > line.Length + mm(5):
        return None
    if "len" in data and abs(line.Length - float(data["len"])) > mm(5):
        return None
    return min(d, line.Length)


def saved_owners(doc):
    """Ids (int) of the supports that may go back to their saved place. A copied support carries
    the record of the original: only the one nearest to the saved place owns it, so copies are
    never stacked on the original."""
    groups = {}
    for el in all_hangers(doc):
        data = read_stamp(el)
        if data:
            groups.setdefault((data.get("pipe"), data.get("d")), []).append((el, data))
    owners = set()
    for (uid, d), items in groups.items():
        if len(items) > 1:
            pipe = doc.GetElement(uid or u"")
            line = pipe_line(pipe) if is_pipe(pipe) else None

            def away(item):
                el, data = item
                if line is not None:
                    c = line.GetEndPoint(0) + line.Direction * float(d or 0)
                    x, y = c.X, c.Y
                elif "x" in data:
                    x, y = data["x"], data["y"]
                else:
                    return 0.0
                pt = el.Location.Point
                return (pt.X - x) ** 2 + (pt.Y - y) ** 2
            items.sort(key=away)
        owners.add(id_int(items[0][0].Id))
    return owners


def locate(doc, hanger, owners=None):
    """Find the pipe a support belongs to now and where along it, after pipes were moved,
    stretched or split. Returns (pipe, dist) or (None, reason).
    With `owners` (from saved_owners) a support that was dragged away goes back to its saved
    place; without it, or for a copy, it goes to the nearest point of the pipe."""
    data = read_stamp(hanger)
    if not data:
        return None, "not placed by Support Generator"
    pt = hanger.Location.Point
    own = owners is not None and id_int(hanger.Id) in owners
    if own and "x" in data:
        pt = DB.XYZ(float(data["x"]), float(data["y"]), pt.Z)
    old_z = data.get("z")

    def fit(pipe):
        line = pipe_line(pipe) if is_pipe(pipe) else None
        if line is None or is_vertical(line):
            return None
        d = line.Direction
        flat = DB.XYZ(d.X, d.Y, 0)
        if flat.GetLength() < 1e-9:
            return None
        flat = flat.Normalize()
        start = line.GetEndPoint(0)
        rel = DB.XYZ(pt.X - start.X, pt.Y - start.Y, 0)
        along_flat = rel.DotProduct(flat)
        side = abs(rel.X * flat.Y - rel.Y * flat.X)
        dist = along_flat / max(flat.DotProduct(DB.XYZ(d.X, d.Y, 0)), 1e-9)
        return line, dist, side

    pipe = doc.GetElement(data.get("pipe") or u"")
    if pipe is not None and is_pipe(pipe):
        vline = pipe_line(pipe)
        if vline is not None and is_vertical(vline):
            # riser: keep the same height along the vertical pipe
            return pipe, min(max(float(data.get("d", 0)), 0.0), vline.Length)
    if pipe is not None:
        dist = _saved_dist(pipe, data) if own else None
        if dist is not None:
            return pipe, dist
        res = fit(pipe)
        if res is not None:
            line, dist, side = res
            if -mm(5) <= dist <= line.Length + mm(5):
                return pipe, min(max(dist, 0.0), line.Length)

    # the pipe was split, shortened or deleted: look for the pipe right under / over the support
    # (older stamps have no pipe height: use the bottom of the support as the pipe bottom)
    low = None
    if old_z is None:
        bb = hanger.get_BoundingBox(None)
        low = bb.Min.Z if bb is not None else None
    box = DB.Outline(DB.XYZ(pt.X - mm(150), pt.Y - mm(150), -1e4), DB.XYZ(pt.X + mm(150), pt.Y + mm(150), 1e4))
    best = None
    for cand in (DB.FilteredElementCollector(doc).WherePasses(run_filter(data.get("kind") or "pipe"))
                 .WhereElementIsNotElementType().WherePasses(DB.BoundingBoxIntersectsFilter(box))):
        res = fit(cand)
        if res is None:
            continue
        line, dist, side = res
        # a split piece lies on the same axis: only accept pipes right on the support
        if dist < -mm(5) or dist > line.Length + mm(5) or side > mm(100):
            continue
        c = line.GetEndPoint(0) + line.Direction * min(max(dist, 0.0), line.Length)
        if old_z is not None:
            dz = abs(c.Z - float(old_z))
        elif low is not None:
            dz = abs(c.Z - outer_diameter(cand) / 2.0 - insulation(cand) - low)
        else:
            dz = 0.0
        if dz > mm(300):
            continue
        score = side + dz
        if best is None or score < best[0]:
            best = (score, cand, min(max(dist, 0.0), line.Length))
    if best is not None:
        return best[1], best[2]
    if own:
        return locate(doc, hanger)      # nothing left at the saved place: try where it is now
    if pipe is None:
        return None, "its pipe was deleted"
    return None, "it is past the end of its pipe"


def copy_identity(src, dst):
    """Keep comments, mark and workset when a support is rebuilt."""
    for bip in (DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS, DB.BuiltInParameter.ALL_MODEL_MARK,
                DB.BuiltInParameter.ELEM_PARTITION_PARAM):
        try:
            a = src.get_Parameter(bip)
            b = dst.get_Parameter(bip)
            if a is None or b is None or b.IsReadOnly or not a.HasValue:
                continue
            if a.StorageType == DB.StorageType.String:
                b.Set(a.AsString() or u"")
            elif a.StorageType == DB.StorageType.Integer:
                b.Set(a.AsInteger())
        except Exception:
            pass


# ------------------------------------------------------------------
# Placement (writes ONLY to the support FamilyInstance — NEVER pipes)
# ------------------------------------------------------------------
def _set_len(el, name, value):
    if not name:
        return True
    p = el.LookupParameter(name)
    if p is None or p.IsReadOnly:
        return False
    try:
        return bool(p.Set(value))
    except Exception:
        return False


def _set_offset(el, value):
    for bip in (DB.BuiltInParameter.INSTANCE_ELEVATION_PARAM,
                DB.BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM):
        p = el.get_Parameter(bip)
        if p is not None and not p.IsReadOnly:
            try:
                p.Set(value)
                return True
            except Exception:
                pass
    return False


def _level_for(doc, pipe):
    lvl = None
    try:
        lvl = pipe.ReferenceLevel
    except Exception:
        pass
    if lvl is None:
        try:
            lvl = doc.GetElement(pipe.LevelId)
        except Exception:
            lvl = None
    return lvl


# gap kept between a support and the concrete / floor / wall it is fixed to (no clash in Navisworks)
TOP_CLEARANCE = mm(1)

MOUNTS = ("ceiling", "floor", "wall", "riser")


def mount_of(profile):
    m = (profile or {}).get("mount") or "ceiling"
    return m if m in MOUNTS else "ceiling"


def with_parts(inst):
    """The instance and its shared nested families (their geometry is not in the host's).
    The Clevis clamp and the Trapeze channel are such parts."""
    out, todo = [], [inst]
    while todo:
        el = todo.pop()
        out.append(el)
        try:
            todo.extend(el.Document.GetElement(i) for i in el.GetSubComponentIds())
        except Exception:
            pass
    return out


def geometry_extreme(inst, direction):
    """Largest value of (point . direction) over the real 3D solids of an instance
    (what Navisworks sees). The bounding box is not used: families often carry symbols or
    references that stick out."""
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    opt.IncludeNonVisibleObjects = False
    best = [None]

    def walk(geo):
        if geo is None:
            return
        for g in geo:
            if isinstance(g, DB.GeometryInstance):
                walk(g.GetInstanceGeometry())
            elif isinstance(g, DB.Solid) and g.Volume > 1e-9:
                for edge in g.Edges:
                    for p in edge.Tessellate():
                        v = p.DotProduct(direction)
                        if best[0] is None or v > best[0]:
                            best[0] = v
    try:
        for el in with_parts(inst):
            walk(el.get_Geometry(opt))
    except Exception:
        return None
    return best[0]


def geometry_top(inst):
    return geometry_extreme(inst, DB.XYZ.BasisZ)


def geometry_points_between(inst, z_lo, z_hi):
    """(x, y) of the real 3D solid edges of an instance (nested parts included) between the
    heights z_lo and z_hi: each edge piece is cut to that band (a straight edge has only its two
    end points, which may both lie outside it)."""
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    opt.IncludeNonVisibleObjects = False
    out = []

    def walk(geo):
        if geo is None:
            return
        for g in geo:
            if isinstance(g, DB.GeometryInstance):
                walk(g.GetInstanceGeometry())
            elif isinstance(g, DB.Solid) and g.Volume > 1e-9:
                for edge in g.Edges:
                    pts = [(p.X, p.Y, p.Z) for p in edge.Tessellate()]
                    out.extend(turncheck.clip_to_band(pts, z_lo, z_hi))
    try:
        for el in with_parts(inst):
            walk(el.get_Geometry(opt))
    except Exception:
        return []
    return out


def _wrap(angle):
    while angle > math.pi:
        angle -= 2 * math.pi
    while angle <= -math.pi:
        angle += 2 * math.pi
    return angle


def _flat(v):
    f = DB.XYZ(v.X, v.Y, 0)
    return f.Normalize() if f.GetLength() > 1e-9 else None


def _rot2d(v, angle):
    c, s = math.cos(angle), math.sin(angle)
    return DB.XYZ(v.X * c - v.Y * s, v.X * s + v.Y * c, 0)


class Placer(object):
    """Places / updates supports of one profile. Use inside an open transaction."""

    def __init__(self, doc, profile, symbol, finder, around_insulation=True,
                 no_structure_rod=mm(1000), wall_reach=mm(2000), store=None):
        self.doc = doc
        self.pf = profile
        self.mount = mount_of(profile)
        self.symbol = symbol
        self.finder = finder
        self.around_ins = around_insulation
        self.no_structure_rod = no_structure_rod
        self.wall_reach = wall_reach
        self.store = store
        self.cache_dirty = False
        self.problems = []          # (element id, message)
        self.no_structure = 0
        self.bad_params = set()
        self._over = {}             # cache_key -> over (in feet)
        # clamp turn check: until one support shows whether the clamp sits across its pipe,
        # each new / adjusted support is measured. If the family is drawn with its clamp on the
        # other axis, the turn is flipped for this run and the supports already done are turned.
        self.pf = dict(profile)     # the turn may change for this run: never touch the saved one
        self._turn_known = not self._turn_checkable()
        self._turn_unsure = []      # supports placed before the turn was known
        self.turn_fixed = 0         # supports turned 90 degrees so their pipe is inside the clamp
        # Pre-load persistent reach_cache (in mm -> feet)
        rc = (store or {}).get("reach_cache") if isinstance(store, dict) else None
        if isinstance(rc, dict):
            for k, v_mm in rc.items():
                try:
                    self._over[k] = mm(float(v_mm))
                except Exception:
                    pass

    # ---------------- profile helpers ----------------
    def _reach_param(self):
        return self.pf.get("p_reach") or self.pf.get("p_top") or u""

    def _reach_extra(self):
        v = self.pf.get("reach_extra_mm")
        if v is None:
            v = self.pf.get("top_extra_mm", 0)
        return mm(v or 0)

    def _embed_mm(self):
        """How far this profile puts a support into the structure (0 without a rod parameter)."""
        return to_mm(self._reach_extra()) if self._reach_param() else 0.0

    def _reach_cache_key(self, inst, size_key):
        fam_name = self.pf.get("family") or inst.Symbol.Family.Name
        sym_name = DB.Element.Name.GetValue(inst.Symbol) or u""
        if not isinstance(size_key, basestring):
            size_key = u"{:g}".format(round(to_mm(size_key), 1))
        return u"{}|{}|{}|{}".format(fam_name, sym_name, self.mount, size_key)

    def _pipe_offset(self, rx, rz=None):
        """Run centre relative to the family origin, in family axes (x, y, z).
        rx = half width across (with insulation), rz = half height (default rx)."""
        if rz is None:
            rz = rx
        pf = self.pf
        origin = pf.get("origin", "level")
        cz_k = pf.get("cz_k", 1.0 if origin == "bottom" else 0.0)

        def g(key, default=0.0):
            v = pf.get(key)
            return float(default if v is None else v)
        return (g("cx_k") * rx + mm(g("cx_mm")), g("cy_k") * rx + mm(g("cy_mm")),
                float(cz_k) * rz + mm(g("cz_mm")))

    def symmetric(self):
        ox, oy, _ = self._pipe_offset(mm(50))
        return self.mount in ("ceiling", "floor") and abs(ox) < 1e-6 and abs(oy) < 1e-6

    def _rect_profile(self):
        return bool(self.pf.get("p_width") or self.pf.get("p_height"))

    def _envelope(self, pipe, dist, partners):
        """Centre, axis frame and half sizes of what the support carries at `dist` along `pipe`:
        the run itself, or the run and its `partners` [(run, dist), ...] (one trapeze for several
        runs side by side). Returns (center, direction, half_w, half_h, insulation)."""
        line = pipe_line(pipe)
        d = line.Direction
        center = line.GetEndPoint(0) + d * dist
        ins = insulation(pipe) if self.around_ins else 0.0
        w, h = outer_size(pipe)
        if not partners:
            return center, d, w / 2.0 + ins, h / 2.0 + ins, insulation(pipe)
        u = _flat(d)
        side = DB.XYZ(-u.Y, u.X, 0)
        lo, hi = -(w / 2.0 + ins), w / 2.0 + ins
        bot, top = center.Z - h / 2.0 - ins, center.Z + h / 2.0 + ins
        for run, rd in partners:
            rl = pipe_line(run)
            if rl is None:
                continue
            c = rl.GetEndPoint(0) + rl.Direction * rd
            ri = insulation(run) if self.around_ins else 0.0
            rw, rh = outer_size(run)
            off = (c - center).DotProduct(side)
            lo = min(lo, off - rw / 2.0 - ri)
            hi = max(hi, off + rw / 2.0 + ri)
            bot = min(bot, c.Z - rh / 2.0 - ri)
            top = max(top, c.Z + rh / 2.0 + ri)
        mid = center + side * ((lo + hi) / 2.0)
        mid = DB.XYZ(mid.X, mid.Y, (bot + top) / 2.0)
        return mid, d, (hi - lo) / 2.0, (top - bot) / 2.0, 0.0

    # ---------------- geometry ----------------
    def _nearest_wall(self, center, dirs, r_out):
        best = None
        for v in dirs:
            start = center + v * (r_out + mm(2))
            dist = self.finder.wall(start, v, self.wall_reach) if self.finder else None
            if dist is not None and (best is None or dist < best[0]):
                best = (dist, v, start + v * dist)
        return best

    def _solve(self, pipe, dist, lvl, partners=None):
        """Everything a support needs at `dist` along `pipe`, relative to level `lvl`.
        `partners`: other runs carried by the same support (multi-run trapeze).
        Returns None (and records why) when it cannot be placed."""
        pf = self.pf
        line = pipe_line(pipe)
        want = profile_kind(pf)
        have = kind_of(pipe)
        if have != want:
            self.problems.append((pipe.Id, u"this support is for a {}, not a {}".format(
                KIND_LABEL[want], KIND_LABEL.get(have, u"run"))))
            return None
        if not self._rect_profile() and not is_round(pipe):
            self.problems.append((pipe.Id, u"rectangular {}: choose a support for rectangular "
                                           u"runs".format(KIND_LABEL[have])))
            return None
        center, d, hw, hh, ins = self._envelope(pipe, dist, partners)
        # hh_all: half height including the insulation even when the clamp goes round the pipe
        hh_all = hh + (0.0 if self.around_ins or partners else insulation(pipe))
        r_out = hh
        level_z = lvl.ProjectElevation
        Z = DB.XYZ.BasisZ
        vertical = is_vertical(line)
        if self.mount == "riser" and not vertical:
            self.problems.append((pipe.Id, "riser supports go on vertical pipes only"))
            return None
        if self.mount != "riser" and vertical:
            self.problems.append((pipe.Id, "vertical pipe: use a riser support"))
            return None

        # family axes in the model
        wall_pt = None
        hang = self.mount == "riser" and bool(pf.get("riser_hang"))
        if self.mount in ("ceiling", "floor"):
            u = _flat(d)
            X = _rot2d(u, math.radians(float(pf.get("rotate", 0) or 0)))
            Y = DB.XYZ(-X.Y, X.X, 0)
        elif hang:
            # riser held by a post hung from the slab: the post (family -X side) goes toward the
            # nearest wall when there is one, so it stays out of the way
            dirs = [DB.XYZ(math.cos(a), math.sin(a), 0) for a in
                    [math.radians(k * 45.0) for k in range(8)]]
            hit = self._nearest_wall(center, dirs, hw)
            X = hit[1].Negate() if hit is not None else DB.XYZ.BasisX
            Y = DB.XYZ(-X.Y, X.X, 0)
        else:
            if self.mount == "wall":
                u = _flat(d)
                side = DB.XYZ(-u.Y, u.X, 0)
                dirs = [side, side.Negate()]
            else:
                dirs = [DB.XYZ(math.cos(a), math.sin(a), 0) for a in
                        [math.radians(k * 45.0) for k in range(8)]]
            hit = self._nearest_wall(center, dirs, hw)
            if hit is None:
                self.problems.append((pipe.Id, "no wall within {:g} mm".format(to_mm(self.wall_reach))))
                return None
            Y = hit[1]
            X = DB.XYZ(Y.Y, -Y.X, 0)
            wall_pt = hit[2]

        ox, oy, oz = self._pipe_offset(hw, hh)
        origin = center - X * ox - Y * oy - Z * oz
        if pf.get("origin") == "level" and self.mount == "ceiling":
            origin = DB.XYZ(origin.X, origin.Y, level_z)

        # where the support must end, and in which direction
        extra = self._reach_extra()
        found = True
        if self.mount == "ceiling":
            dirv = Z
            soffit = None
            if self.finder:
                # wide supports: the rods are at the sides, so look up there too (lowest wins)
                k = hw if (partners or self._rect_profile() or pf.get("size_add_mm")) else 0.0
                fl = _flat(d)
                side = DB.XYZ(-fl.Y, fl.X, 0)
                for dx in ((0.0, -k, k) if k else (0.0,)):
                    p = center + side * dx
                    hit = self.finder.above(DB.XYZ(p.X, p.Y, center.Z + hh_all + mm(2)))
                    if hit is not None and (soffit is None or hit < soffit):
                        soffit = hit
            if soffit is None:
                found = False
                soffit = center.Z + r_out + self.no_structure_rod
            target = soffit + extra
        elif hang:
            dirv = Z
            post = center - X * (hw + mm(pf.get("post_mm", 70) or 0))
            soffit = self.finder.above(post) if self.finder else None
            if soffit is None:
                found = False
                soffit = center.Z + self.no_structure_rod
            target = soffit + extra
        elif self.mount == "floor":
            dirv = Z.Negate()
            floor = None
            if self.finder:
                z0 = center.Z - hh_all - mm(2)
                k = hw + mm(80)
                for dx, dy in ((0, 0), (k, 0), (-k, 0), (0, k), (0, -k)):
                    p = center + X * dx + Y * dy
                    hit = self.finder.below(DB.XYZ(p.X, p.Y, z0))
                    if hit is not None and (floor is None or hit > floor):
                        floor = hit
            if floor is None:
                found = False
                floor = center.Z - r_out - self.no_structure_rod
            target = -(floor - extra)
        else:
            dirv = Y
            target = wall_pt.DotProduct(Y) + extra
        reach = target - origin.DotProduct(dirv)

        size = 2 * hw if pf.get("size_is", "diameter") == "diameter" else hw
        size += mm(pf.get("size_add_mm", 0) or 0)
        values = [(pf.get("p_size"), size), (pf.get("p_ins"), ins)]
        for name in pf.get("also_size") or []:
            values.append((name, size))
        for name, add_mm in sorted((pf.get("size_plus_mm") or {}).items()):
            values.append((name, 2 * hw + mm(add_mm)))      # e.g. frame width = pipe + 300 mm
        # rectangular runs (and trapezes): width and height of the duct / tray / group
        width = 2 * hw + mm(pf.get("width_add_mm", 0) or 0)
        height = 2 * hh + mm(pf.get("height_add_mm", 0) or 0)
        values.append((pf.get("p_width"), width))
        values.append((pf.get("p_height"), height))
        for name in pf.get("also_width") or []:
            values.append((name, width))
        size_key = (u"{:g}".format(round(to_mm(size), 1)) if not self._rect_profile() else
                    u"{:g}x{:g}".format(round(to_mm(width), 1), round(to_mm(height), 1)))
        for name, value_mm in sorted((pf.get("fixed_mm") or {}).items()):
            values.append((name, mm(value_mm)))
        if pf.get("origin") == "level" and self.mount == "ceiling":
            values.append((pf.get("p_center"), center.Z - level_z))
        angle = math.atan2(X.Y, X.X)
        return {"center": center, "origin": origin, "offset": origin.Z - level_z, "values": values,
                "reach": reach, "target": target, "dirv": dirv, "size": size, "size_key": size_key,
                "angle": angle, "found": found}

    # ---------------- writing ----------------
    def _apply(self, inst, s):
        _set_offset(inst, s["offset"])
        for name, value in s["values"]:
            if name and not _set_len(inst, name, value):
                self.bad_params.add(name)
        self._set_reach(inst, s)
        if not s["found"]:
            self.no_structure += 1

    def _set_reach(self, inst, s):
        """Set the rod / post / arm parameter in a SINGLE pass when calibrated in `reach_cache`
        (zero `doc.Regenerate()` per support). Uncalibrated sizes are measured once and cached."""
        name = self._reach_param()
        if not name:
            return
        if self._set_exact_reach(inst, s, name):
            return
        ckey = self._reach_cache_key(inst, s.get("size_key") or s["size"])
        over = self._over.get(ckey)
        if over is None:
            if not _set_len(inst, name, s["reach"]):
                self.bad_params.add(name)
                return
            self.doc.Regenerate()
            end = geometry_extreme(inst, s["dirv"])
            over = (end - s["target"]) if end is not None else 0.0
            if abs(over) > mm(1000):        # the parameter does not drive that end: leave it
                over = 0.0
            if end is not None:
                self._over[ckey] = over
            if end is not None and isinstance(self.store, dict):
                self.store.setdefault("reach_cache", {})[ckey] = round(to_mm(over), 3)
                self.cache_dirty = True
            # Opportunistically cache a crisp 3D shaded preview for custom user families
            fam_name = self.pf.get("family") or u""
            if fam_name:
                b_png = os.path.join(BUILTIN_PREVIEWS_DIR, fam_name + u".png")
                u_png = os.path.join(_user_previews_dir(), fam_name + u".png")
                if not os.path.isfile(b_png) and not os.path.isfile(u_png):
                    render_instance_preview_png(inst, u_png, 256)
        s["final_reach"] = s["reach"] - over - embed.gap(self._reach_extra(), TOP_CLEARANCE)
        if not _set_len(inst, name, s["final_reach"]):
            self.bad_params.add(name)

    def _set_exact_reach(self, inst, s, name):
        """Profiles with `p_end`: p_reach is the distance to the structure itself, so nothing is
        measured or cached. When the family cannot get that short (the run is too close), the
        support is kept and listed in `problems`. Returns False when the profile / family has no
        such parameter."""
        end_name = self.pf.get("p_end")
        end = inst.LookupParameter(end_name) if end_name else None
        if end is None:
            return False
        s["final_reach"] = s["reach"] - embed.gap(self._reach_extra(), TOP_CLEARANCE)
        # an earlier try of the same support (moved off a clash) no longer counts
        self.problems = [x for x in self.problems if x[0] != inst.Id]
        if not _set_len(inst, name, s["final_reach"]):
            self.bad_params.add(name)
            return True
        self.doc.Regenerate()
        short = embed.too_close(s["reach"], end.AsDouble(), mm(0.5))
        if short:
            self.problems.append((inst.Id, u"placed, but it goes {:.0f} mm into the wall: the pipe "
                                           u"centre is {:.0f} mm from the wall and this support "
                                           u"needs {:.0f} mm".format(
                                               to_mm(short), to_mm(s["reach"]), to_mm(end.AsDouble()))))
        return True

    # ---------------- clamp turn check ----------------
    def _turn_checkable(self):
        """Only a single round pipe in a clamp centred on the family origin, hung from the
        ceiling or standing on the floor, can be measured and turned in place."""
        return (self.mount in ("ceiling", "floor") and profile_kind(self.pf) == "pipe"
                and not self._rect_profile() and self.symmetric())

    def _turn_90(self, inst):
        pt = inst.Location.Point
        axis = DB.Line.CreateBound(DB.XYZ(pt.X, pt.Y, 0), DB.XYZ(pt.X, pt.Y, 1))
        DB.ElementTransformUtils.RotateElement(self.doc, inst.Id, axis, math.pi / 2)

    def _check_turn(self, inst, pipe, dist, partners):
        """Measure the clamp of `inst` around its pipe until one support tells whether the
        family's turn is right. When it is not, flip the turn for the rest of this run and turn
        this support and the ones placed before it by 90 degrees."""
        if self._turn_known or partners:
            return
        line = pipe_line(pipe)
        u = _flat(line.Direction) if line is not None else None
        if u is None:
            return
        c = line.GetEndPoint(0) + line.Direction * dist
        r = outer_diameter(pipe) / 2.0 + (insulation(pipe) if self.around_ins else 0.0)
        try:
            self.doc.Regenerate()
            # a band just above the pipe centre: the two sides of a ring or clevis are there,
            # the rod is higher and a pipe shield (lower half) is lower
            pts = geometry_points_between(inst, c.Z + r * 0.15, c.Z + r * 0.75)
        except Exception:
            return
        along, across = turncheck.spans(pts, c.X, c.Y, u.X, u.Y)
        if along is None or max(along, across) < r:      # no clamp found around the pipe
            self._turn_unsure.append(inst.Id)
            return
        found = turncheck.verdict(along, across)
        if found is None:
            self._turn_unsure.append(inst.Id)
            return
        self._turn_known = True
        if found == "ok":
            self._turn_unsure = []
            return
        self.pf["rotate"] = turncheck.flipped(self.pf.get("rotate", 0))
        for el_id in self._turn_unsure + [inst.Id]:
            el = self.doc.GetElement(el_id)
            if el is None:
                continue
            try:
                self._turn_90(el)
                self.turn_fixed += 1
            except Exception:
                pass
        self._turn_unsure = []

    def _turn_to(self, inst, s, exact):
        o = s["origin"]
        hand = inst.HandOrientation
        turn = _wrap(s["angle"] - math.atan2(hand.Y, hand.X))
        if abs(turn) < math.radians(0.5):
            return False
        if not exact and abs(abs(turn) - math.pi) < math.radians(0.5):
            return False        # a symmetric clamp: 180 degrees off is as good as right
        axis = DB.Line.CreateBound(DB.XYZ(o.X, o.Y, 0), DB.XYZ(o.X, o.Y, 1))
        DB.ElementTransformUtils.RotateElement(self.doc, inst.Id, axis, turn)
        return True

    def place(self, pipe, dist, partners=None, path=None):
        """Place one support on `pipe` at `dist` (feet from its start). Returns the instance or None.
        `partners` [(run, dist), ...]: other runs the same support carries (multi-run trapeze).
        `path`: id of the continuous path (bus) it belongs to, saved in its stamp."""
        doc = self.doc
        line = pipe_line(pipe)
        lvl = _level_for(doc, pipe)
        if line is None or lvl is None:
            self.problems.append((pipe.Id, "not a straight pipe or has no level"))
            return None
        s = self._solve(pipe, dist, lvl, partners)
        if s is None:
            return None
        o = s["origin"]
        try:
            inst = doc.Create.NewFamilyInstance(DB.XYZ(o.X, o.Y, 0), self.symbol, lvl,
                                                DB.Structure.StructuralType.NonStructural)
        except Exception as ex:
            self.problems.append((pipe.Id, "could not place the family: {}".format(ex)))
            return None
        try:
            self._turn_to(inst, s, exact=True)
        except Exception:
            pass
        self._apply(inst, s)
        self._check_turn(inst, pipe, dist, partners)
        stamp(inst, pipe, dist, pipe_center_z(pipe, dist), partners, path=path,
              embed_mm=self._embed_mm())
        return inst

    def adjust(self, inst, pipe, dist, partners=None):
        """Move / resize an existing support so it sits on `pipe` at `dist` again (zero extra
        `doc.Regenerate()` when calibrated). Returns True if anything changed.
        A multi-run trapeze finds its other runs again from its record when `partners` is None."""
        doc = self.doc
        lvl = doc.GetElement(inst.LevelId) or _level_for(doc, pipe)
        if pipe_line(pipe) is None or lvl is None:
            self.problems.append((inst.Id, "pipe is not straight or support has no level"))
            return False
        if partners is None:
            partners = group_partners(self.doc, pipe, dist, (read_stamp(inst) or {}).get("group"))
        s = self._solve(pipe, dist, lvl, partners)
        if s is None:
            return False
        before = self._read(inst)
        o = s["origin"]
        pt = inst.Location.Point
        move = DB.XYZ(o.X - pt.X, o.Y - pt.Y, 0)
        moved = False
        if move.GetLength() > mm(0.5):
            DB.ElementTransformUtils.MoveElement(doc, inst.Id, move)
            moved = True
        exact = not self.symmetric()
        turned = self._turn_to(inst, s, exact)
        self._apply(inst, s)
        fixed_before = self.turn_fixed
        self._check_turn(inst, pipe, dist, partners)
        turned = turned or self.turn_fixed > fixed_before
        stamp(inst, pipe, dist, pipe_center_z(pipe, dist), partners, embed_mm=self._embed_mm())
        # compare with what was written: Revit may still read back old values until it regenerates
        want = dict((n, v) for n, v in s["values"] if n and n not in self.bad_params)
        want[u""] = s["offset"]
        if "final_reach" in s and self._reach_param() not in self.bad_params:
            want[self._reach_param()] = s["final_reach"]
        return moved or turned or any(
            before.get(n) is None or abs(before[n] - v) > mm(0.1) for n, v in want.items())

    def _read(self, inst):
        """{driven parameter: value} of a support; its offset from the level is under u''."""
        names = [self.pf.get(k) for k in ("p_size", "p_center", "p_ins")] + [self._reach_param()] + \
            list(self.pf.get("also_size") or []) + list((self.pf.get("fixed_mm") or {}).keys()) + \
            [self.pf.get("p_width"), self.pf.get("p_height")] + list(self.pf.get("also_width") or []) + \
            list((self.pf.get("size_plus_mm") or {}).keys())
        out = {}
        for name in names:
            p = inst.LookupParameter(name) if name else None
            if p is not None:
                out[name] = p.AsDouble()
        off = inst.get_Parameter(DB.BuiltInParameter.INSTANCE_ELEVATION_PARAM) or \
            inst.get_Parameter(DB.BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM)
        out[u""] = off.AsDouble() if off is not None else None
        return out
    def replace(self, old, pipe, dist, partners=None):
        """Place a support of this profile where `old` is, then delete `old`. Returns the new one."""
        inst = self.place(pipe, dist, partners)
        if inst is None:
            return None
        copy_identity(old, inst)
        old_data = read_stamp(old) or {}
        kept = dict((k, old_data[k]) for k in FLAG_KEYS if k in old_data)
        if kept:
            set_flags(inst, **kept)
        try:
            self.doc.Delete(old.Id)
        except Exception:
            pass
        return inst


def pipe_top(pipe, dist):
    """Point on top of the pipe (or its insulation) at `dist` along it."""
    line = pipe_line(pipe)
    c = line.GetEndPoint(0) + line.Direction * dist
    return DB.XYZ(c.X, c.Y, c.Z + outer_diameter(pipe) / 2.0 + insulation(pipe))


# ------------------------------------------------------------------
# Exact point projection onto pipes (2D plans, single-line FF, sections, locked 3D)
# ------------------------------------------------------------------
def pipe_index(doc, view, candidate_pipes=None, kind="pipe"):
    """Straight runs of `kind` as plain numbers, read once so every click is instant:
    [(pipe, (ax, ay, az), (dx, dy, dz), length, vertical?), ...].
    `candidate_pipes` (e.g. the selected runs) or every run of that kind visible in `view`."""
    if candidate_pipes:
        candidate_pipes = [p for p in candidate_pipes if is_pipe(p, kind)]
    if not candidate_pipes:
        candidate_pipes = DB.FilteredElementCollector(doc, view.Id) \
            .WherePasses(run_filter(kind)).WhereElementIsNotElementType()
    out = []
    for p in candidate_pipes:
        line = pipe_line(p) if is_pipe(p) else None
        if line is None:
            continue
        a, d = line.GetEndPoint(0), line.Direction
        out.append((p, (a.X, a.Y, a.Z), (d.X, d.Y, d.Z), line.Length, is_vertical(line)))
    return out


def project_point_to_pipes(index, view_dir, picked_pt, mount="ceiling", max_dist=mm(1500)):
    """The pipe of `index` (see pipe_index) nearest to `picked_pt` as seen along `view_dir`.
    When pipes overlap on screen the one closest to the viewer wins.
    Returns `(pipe, dist)` or `(None, 'vertical' | 'none')`."""
    v = view_dir.Normalize()
    vx, vy, vz = v.X, v.Y, v.Z
    px, py, pz = picked_pt.X, picked_pt.Y, picked_pt.Z
    best = None
    wrong = False
    for pipe, (ax, ay, az), (dx, dy, dz), length, vertical in index:
        wx, wy, wz = ax - px, ay - py, az - pz
        k = wx * vx + wy * vy + wz * vz
        wx, wy, wz = wx - k * vx, wy - k * vy, wz - k * vz
        m = dx * vx + dy * vy + dz * vz
        ex, ey, ez = dx - m * vx, dy - m * vy, dz - m * vz
        e2 = ex * ex + ey * ey + ez * ez
        if e2 > 1e-9:
            u = min(max(-(wx * ex + wy * ey + wz * ez) / e2, 0.0), length)
        else:                               # the pipe points at the viewer (a riser in plan)
            u = length * 0.5
        qx, qy, qz = wx + ex * u, wy + ey * u, wz + ez * u
        err = math.sqrt(qx * qx + qy * qy + qz * qz)
        if err > max_dist:
            continue
        if vertical != (mount == "riser"):
            wrong = True
            continue
        near = (ax + dx * u) * vx + (ay + dy * u) * vy + (az + dz * u) * vz
        score = (round(err, 2), -near)      # 0.01 ft = 3 mm: same place on screen
        if best is None or score < best[0]:
            best = (score, pipe, u)
    if best is not None:
        return best[1], best[2]
    return None, ("vertical" if wrong else "none")

# ------------------------------------------------------------------
# Click mode: orange markers that show where supports will go.
# They are temporary elements: deleted again before the supports are placed.
# ------------------------------------------------------------------
MARKER_RGB = (255, 128, 0)


def _solid_fill(doc):
    for fp in DB.FilteredElementCollector(doc).OfClass(DB.FillPatternElement):
        try:
            pat = fp.GetFillPattern()
            if pat.IsSolidFill and pat.Target == DB.FillPatternTarget.Drafting:
                return fp.Id
        except Exception:
            pass
    return None


def _circle_loop(center, radius):
    loop = DB.CurveLoop()
    loop.Append(DB.Arc.Create(center, radius, 0, math.pi, DB.XYZ.BasisX, DB.XYZ.BasisY))
    loop.Append(DB.Arc.Create(center, radius, math.pi, 2 * math.pi, DB.XYZ.BasisX, DB.XYZ.BasisY))
    return loop


def _arrow_solids(tip, size):
    """Downward arrow whose point touches `tip`: a cone and a shaft above it."""
    head = size * 0.38
    head_r = size * 0.17
    shaft_r = size * 0.055
    GCU = DB.GeometryCreationUtilities
    prof = DB.CurveLoop()
    a = tip
    b = tip + DB.XYZ(head_r, 0, head)
    c = tip + DB.XYZ(0, 0, head)
    prof.Append(DB.Line.CreateBound(a, b))
    prof.Append(DB.Line.CreateBound(b, c))
    prof.Append(DB.Line.CreateBound(c, a))
    frame = DB.Frame(tip, DB.XYZ.BasisX, DB.XYZ.BasisY, DB.XYZ.BasisZ)
    cone = GCU.CreateRevolvedGeometry(frame, List[DB.CurveLoop]([prof]), 0, 2 * math.pi)
    shaft = GCU.CreateExtrusionGeometry(List[DB.CurveLoop]([_circle_loop(c, shaft_r)]),
                                        DB.XYZ.BasisZ, size - head)
    return [cone, shaft]


class Markers(object):
    """Temporary orange arrows (3D views) or target circles (plans / sections).
    Every method must run inside an open transaction."""

    def __init__(self, doc, view):
        self.doc = doc
        self.view = view
        self.items = []                 # [pipe, dist, [element ids]]
        try:
            scale = float(view.Scale or 100)
        except Exception:
            scale = 100.0
        self.size = min(max(mm(7) * scale, mm(250)), mm(2000))
        self.is3d = isinstance(view, DB.View3D)
        ogs = DB.OverrideGraphicSettings()
        col = DB.Color(*MARKER_RGB)
        ogs.SetProjectionLineColor(col)
        ogs.SetProjectionLineWeight(6)
        fill = _solid_fill(doc)
        if fill is not None:
            try:
                ogs.SetSurfaceForegroundPatternId(fill)
                ogs.SetSurfaceForegroundPatternColor(col)
            except Exception:
                pass
        self.ogs = ogs

    def _find(self, pipe, dist):
        tol = max(mm(100), self.size * 0.25)
        for i, (p, d, _) in enumerate(self.items):
            if p.Id == pipe.Id and abs(d - dist) < tol:
                return i
        return -1

    def toggle(self, pipe, dist):
        """Add a marker, or remove it when you click the same spot again. True = added."""
        i = self._find(pipe, dist)
        if i >= 0:
            for eid in self.items[i][2]:
                try:
                    self.doc.Delete(eid)
                except Exception:
                    pass
            del self.items[i]
            return False
        tip = pipe_top(pipe, dist)
        ids = self._draw(tip, pipe_line(pipe).Direction)
        self.items.append([pipe, dist, ids])
        return True

    def _draw(self, tip, direction):
        doc, view = self.doc, self.view
        ids = []
        if self.is3d:
            ds = DB.DirectShape.CreateElement(doc, DB.ElementId(DB.BuiltInCategory.OST_GenericModel))
            ds.SetShape(List[DB.GeometryObject](_arrow_solids(tip, self.size)))
            try:
                ds.Name = u"IronTools support marker"
            except Exception:
                pass
            ids.append(ds.Id)
        else:
            n = view.ViewDirection
            o = view.Origin
            p = tip - n * (tip - o).DotProduct(n)
            u = view.RightDirection
            v = view.UpDirection
            r = self.size * 0.22
            for a0, a1 in ((0, math.pi), (math.pi, 2 * math.pi)):
                arc = DB.Arc.Create(p, r, a0, a1, u, v)
                ids.append(doc.Create.NewDetailCurve(view, arc).Id)
            across = DB.XYZ(-direction.Y, direction.X, 0)
            across = across - n * across.DotProduct(n)
            if across.GetLength() > 1e-6:
                across = across.Normalize() * (r * 1.8)
                ids.append(doc.Create.NewDetailCurve(
                    view, DB.Line.CreateBound(p - across, p + across)).Id)
        for eid in ids:
            try:
                view.SetElementOverrides(eid, self.ogs)
            except Exception:
                pass
        return ids

    def clear(self):
        for _, _, ids in self.items:
            for eid in ids:
                try:
                    self.doc.Delete(eid)
                except Exception:
                    pass
        self.items = []

    def spots(self):
        return [(p, d) for p, d, _ in self.items]


# ------------------------------------------------------------------
# Automatic per-pipe planning + Continuous Path planning (Fire Fighting runs)
# ------------------------------------------------------------------
def plan_auto(pipes, edge, spacing=None, by_size=False, skip_existing=None, min_gap=mm(150),
              mount="ceiling"):
    """List of (pipe, dist) for automatic placement + counts of skipped pipes."""
    plan = []
    vertical = short = 0
    for pipe in pipes:
        line = pipe_line(pipe)
        if line is None:
            continue
        if is_vertical(line) != (mount == "riser"):
            vertical += 1
            continue
        if line.Length < mm(100):
            short += 1
            continue
        step = spacing_for(pipe) if by_size or not spacing else spacing
        taken = (skip_existing or {}).get(pipe.UniqueId, [])
        for dist in stations(line.Length, edge, step):
            if any(abs(dist - t) < min_gap for t in taken):
                continue
            plan.append((pipe, dist))
    return plan, vertical, short


def find_partners(lead, dist, candidates, max_width=mm(1500), max_drop=mm(300)):
    """Runs of `candidates` that one trapeze at `dist` along `lead` can carry too: same kind,
    parallel, side by side (the whole group no wider than `max_width` centre to centre) and with
    their bottom within `max_drop` of the lead's bottom. Returns [(run, dist along it), ...]."""
    line = pipe_line(lead)
    if line is None:
        return []
    c = line.GetEndPoint(0) + line.Direction * dist
    kind = kind_of(lead)
    lead_bot = c.Z - outer_diameter(lead) / 2.0 - insulation(lead)
    u = _flat(line.Direction)
    side_dir = DB.XYZ(-u.Y, u.X, 0)
    found = []
    for run in candidates:
        if run is None or run.Id == lead.Id or kind_of(run) != kind:
            continue
        res = _cross_point(run, c, line.Direction, max_side=max_width)
        if res is None:
            continue
        rl = pipe_line(run)
        p = rl.GetEndPoint(0) + rl.Direction * res[0]
        bot = p.Z - outer_diameter(run) / 2.0 - insulation(run)
        if abs(bot - lead_bot) > max_drop:
            continue
        found.append((DB.XYZ(p.X - c.X, p.Y - c.Y, 0).DotProduct(side_dir), run, res[0]))
    # keep the group within max_width: closest runs first
    found.sort(key=lambda x: abs(x[0]))
    lo = hi = 0.0
    out = []
    for off, run, d in found:
        if max(hi, off) - min(lo, off) > max_width:
            continue
        lo, hi = min(lo, off), max(hi, off)
        out.append((run, d))
    return out


def group_leads(runs, max_width=mm(1500)):
    """Split selected runs into bundles of parallel runs side by side. Returns
    [(lead run, [other runs of its bundle]), ...]; the longest run of a bundle leads it."""
    runs = [r for r in runs if pipe_line(r) is not None]
    runs.sort(key=lambda r: -pipe_line(r).Length)
    used = set()
    out = []
    for lead in runs:
        if id_int(lead.Id) in used:
            continue
        used.add(id_int(lead.Id))
        line = pipe_line(lead)
        mates = []
        for r in runs:
            if id_int(r.Id) in used or kind_of(r) != kind_of(lead):
                continue
            # beside the lead somewhere along it (check its middle and its ends)
            rl = pipe_line(r)
            for k in (0.5, 0.0, 1.0):
                pt = rl.Evaluate(k, True)
                proj = line.Project(pt)
                if proj is None:
                    continue
                if _cross_point(r, proj.XYZPoint, line.Direction, max_side=max_width) is not None:
                    mates.append(r)
                    used.add(id_int(r.Id))
                    break
        out.append((lead, mates))
    return out


def _merge_intervals(intervals):
    """Merge overlapping or touching `[a, b]` intervals (`a <= b`)."""
    valid = [
        [float(a), float(b)]
        for a, b in intervals
        if b > a + 1e-9
    ]
    if not valid:
        return []
    valid.sort(key=lambda iv: (iv[0], iv[1]))
    merged = [valid[0]]
    for a, b in valid[1:]:
        if a <= merged[-1][1] + 1e-6:
            if b > merged[-1][1]:
                merged[-1][1] = b
        else:
            merged.append([a, b])
    return merged


class PathGeom(object):
    """Geometry of a continuous path (bus) made of an ordered chain of split pipes: the path
    coordinate `s` (feet from the start of the first pipe, through fitting gaps), the forbidden
    fitting zones, and `s` <-> (pipe, local dist) mapping. Read-only: never changes the pipes.
    .total (ft), .zones [[a, b], ...] merged, .pipes (set of UniqueIds), .vertical / .short
    (skipped pipe counts), .segs [(pipe, line, entry_idx, exit_idx, s_start, s_end)]."""

    def __init__(self, ordered_pipes, first_click_pt=None, fitting_clearance=mm(100), mount="ceiling"):
        self.segs = []
        self.zones = []
        self.total = 0.0
        self.end_has_fit = False
        self.clr_ft = max(0.0, float(fitting_clearance))
        valid = []
        vertical = short = 0
        for p in ordered_pipes:
            line = pipe_line(p) if is_pipe(p) else None
            if line is None:
                continue
            if is_vertical(line) != (mount == "riser"):
                vertical += 1
                continue
            if line.Length < mm(20):
                short += 1
                continue
            valid.append((p, line))
        self.vertical, self.short = vertical, short
        self.pipes = set(p.UniqueId for p, _ in valid)
        if not valid:
            return

        # 1) Orient each pipe along the path: (pipe, line, entry_idx, exit_idx, s_start, s_end)
        segs = self.segs
        if len(valid) == 1:
            p0, l0 = valid[0]
            e0, e1 = l0.GetEndPoint(0), l0.GetEndPoint(1)
            if first_click_pt is not None and (first_click_pt - e1).GetLength() < (first_click_pt - e0).GetLength():
                entry_idx, exit_idx = 1, 0
            else:
                entry_idx, exit_idx = 0, 1
            segs.append((p0, l0, entry_idx, exit_idx, 0.0, l0.Length))
        else:
            p0, l0 = valid[0]
            p1, l1 = valid[1]
            best_pair = None
            for a in (0, 1):
                for b in (0, 1):
                    d_ab = (l0.GetEndPoint(a) - l1.GetEndPoint(b)).GetLength()
                    if best_pair is None or d_ab < best_pair[0]:
                        best_pair = (d_ab, a, b)
            exit0 = best_pair[1]
            entry0 = 1 - exit0
            segs.append((p0, l0, entry0, exit0, 0.0, l0.Length))
            prev_exit_pt = l0.GetEndPoint(exit0)
            cum_s = l0.Length

            for pk, lk in valid[1:]:
                d0 = (lk.GetEndPoint(0) - prev_exit_pt).GetLength()
                d1 = (lk.GetEndPoint(1) - prev_exit_pt).GetLength()
                if d0 <= d1:
                    entry_k, exit_k, gap = 0, 1, d0
                else:
                    entry_k, exit_k, gap = 1, 0, d1
                s_start = cum_s + gap
                s_end = s_start + lk.Length
                segs.append((pk, lk, entry_k, exit_k, s_start, s_end))
                prev_exit_pt = lk.GetEndPoint(exit_k)
                cum_s = s_end

        total_len = segs[-1][5]
        self.total = total_len
        if total_len <= 0:
            return

        # 2) Build forbidden zones around every junction / fitting gap and connected outer ends
        clr_ft = self.clr_ft
        raw_zones = []
        # Outer start of Pipe 1 if connected to a fitting
        if clr_ft > 0 and _end_has_fitting(segs[0][0], segs[0][2]):
            raw_zones.append((0.0, min(clr_ft, total_len)))
        # Every internal pipe-to-pipe junction (including the physical fitting body gap)
        for i in range(len(segs) - 1):
            z_a = max(0.0, segs[i][5] - clr_ft)
            z_b = min(total_len, segs[i + 1][4] + clr_ft)
            raw_zones.append((z_a, z_b))
        # Outer end of last pipe if connected to a fitting
        self.end_has_fit = _end_has_fitting(segs[-1][0], segs[-1][3])
        if clr_ft > 0 and self.end_has_fit:
            raw_zones.append((max(0.0, total_len - clr_ft), total_len))

        self.zones = _merge_intervals(raw_zones)

    def find_zone(self, s):
        """Return `(z0, z1)` if `s` is strictly inside a forbidden zone (the zones include the
        physical fitting gaps). The zone edges themselves are valid spots."""
        for z0, z1 in self.zones:
            if z0 + 1e-6 < s < z1 - 1e-6:
                return (z0, z1)
        return None

    def spot(self, s):
        """Map path coordinate `s` onto `(pipe, local_dist)`, or None if not on a pipe."""
        total_len = self.total
        if s < -1e-6 or s > total_len + 1e-6:
            return None
        s = min(max(s, 0.0), total_len)
        for pk, lk, entry_k, _, s0, s1 in self.segs:
            if s0 - 1e-6 <= s <= s1 + 1e-6:
                u = min(max(s - s0, 0.0), lk.Length)
                local_d = u if entry_k == 0 else (lk.Length - u)
                return (pk, local_d)
        return None

    def s_of(self, pipe_uid, local_d):
        """Path coordinate of the spot `local_d` (feet from the pipe's start) on a pipe of the
        path, or None when the pipe is not on the path."""
        for pk, lk, entry_k, _, s0, s1 in self.segs:
            if pk.UniqueId == pipe_uid:
                d = min(max(float(local_d), 0.0), lk.Length)
                u = d if entry_k == 0 else (lk.Length - d)
                return s0 + u
        return None


def plan_continuous_path(ordered_pipes, starting_distance, spacing, fitting_clearance=mm(100),
                         end_support=False, first_click_pt=None, skip_existing=None,
                         min_gap=mm(150), mount="ceiling"):
    """Plan `(pipe, local_dist)` along an ordered chain of split pipes (`P_1 .. P_n`):
    - `starting_distance` is applied ONCE at the start of `P_1` (never restarted on `P_2..P_n`).
    - Maintains cumulative distance `spacing` across inline Tees / Reducers / Crosses / Elbows.
    - If a support would land inside a fitting gap or within `fitting_clearance` of a connected
      pipe end, shifts it backward (`fitting_clearance` before the fitting) and resets `spacing`
      from that shifted spot (falls back to `fitting_clearance` after the fitting only when
      backward would collide with the previous support).
    Returns `(plan, vertical_skipped, short_skipped)`."""
    geom = PathGeom(ordered_pipes, first_click_pt, fitting_clearance, mount)
    vertical, short = geom.vertical, geom.short
    if not geom.segs or geom.total <= 0:
        return [], vertical, short
    total_len = geom.total
    clr_ft = geom.clr_ft
    end_has_fit = geom.end_has_fit
    _find_zone = geom.find_zone
    _to_pipe_spot = geom.spot

    # 3) Walk the continuous path: Starting distance ONCE -> fixed spacing with reset on shift
    s_positions = []
    start_s = max(0.0, float(starting_distance))
    if start_s <= total_len + 1e-6:
        z = _find_zone(start_s)
        if z is not None:
            # At the very start of Pipe 1, push past the start fitting clearance
            cand_fwd = z[1]
            cand_bwd = z[0]
            if cand_bwd >= mm(15) and _to_pipe_spot(cand_bwd) is not None:
                start_s = cand_bwd
            else:
                start_s = cand_fwd
        if start_s <= total_len - 1e-6 and _to_pipe_spot(start_s) is not None:
            s_positions.append(start_s)

    step = max(mm(100), float(spacing))
    if s_positions:
        last_s = s_positions[-1]
        guard = 0
        while guard < 10000:
            guard += 1
            cand = last_s + step
            if cand > total_len + 1e-6:
                break
            z = _find_zone(cand)
            if z is None and _to_pipe_spot(cand) is not None:
                actual_s = cand
            else:
                if z is None:
                    break
                bwd, fwd = z[0], z[1]
                # Primary rule: shift BACKWARD before the fitting so span <= spacing
                if bwd >= last_s + min_gap and _to_pipe_spot(bwd) is not None and _find_zone(bwd) is None:
                    actual_s = bwd
                # Fallback: if backward collides with previous support (short nipple), shift forward
                elif fwd <= total_len - 1e-6 and fwd >= last_s + min_gap \
                        and _to_pipe_spot(fwd) is not None and _find_zone(fwd) is None:
                    actual_s = fwd
                else:
                    # Advance past this zone and try continuing
                    if fwd <= last_s + 1e-6 or fwd > total_len:
                        break
                    last_s = fwd
                    continue
            s_positions.append(actual_s)
            # Reset spacing count from the actual placed support!
            last_s = actual_s

    # 4) Optional extra support near the end of the last pipe
    if end_support and total_len > 0:
        end_margin = max(float(starting_distance), clr_ft if end_has_fit else 0.0)
        end_s = total_len - end_margin
        if end_s > 0:
            z = _find_zone(end_s)
            if z is not None:
                end_s = z[0]
            prev_s = s_positions[-1] if s_positions else -1e9
            if end_s >= prev_s + min_gap and _to_pipe_spot(end_s) is not None and _find_zone(end_s) is None:
                s_positions.append(end_s)

    # 5) Convert to `(pipe, local_dist)` and filter out spots already supported
    plan = []
    for s in s_positions:
        spot = _to_pipe_spot(s)
        if spot is None:
            continue
        pipe, local_d = spot
        taken = (skip_existing or {}).get(pipe.UniqueId, [])
        if any(abs(local_d - t) < min_gap for t in taken):
            continue
        plan.append((pipe, local_d))

    return plan, vertical, short


# ------------------------------------------------------------------
# Fast Clash check (pre-filtered by work zone + support BoundingBox first)
# ------------------------------------------------------------------
CLASH_CATS = [DB.BuiltInCategory.OST_Floors, DB.BuiltInCategory.OST_Roofs,
              DB.BuiltInCategory.OST_StructuralFraming, DB.BuiltInCategory.OST_StructuralColumns,
              DB.BuiltInCategory.OST_StructuralFoundation, DB.BuiltInCategory.OST_Walls]


def _solids(inst):
    opt = DB.Options()
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    out = []

    def walk(g):
        if g is None:
            return
        for x in g:
            if isinstance(x, DB.GeometryInstance):
                walk(x.GetInstanceGeometry())
            elif isinstance(x, DB.Solid) and x.Volume > 1e-9:
                out.append(x)
    for el in with_parts(inst):
        try:
            walk(el.get_Geometry(opt))
        except Exception:
            pass
    return out


MEP_CATS = [DB.BuiltInCategory.OST_DuctCurves, DB.BuiltInCategory.OST_DuctFitting,
            DB.BuiltInCategory.OST_FlexDuctCurves, DB.BuiltInCategory.OST_CableTray,
            DB.BuiltInCategory.OST_CableTrayFitting, DB.BuiltInCategory.OST_Conduit,
            DB.BuiltInCategory.OST_ConduitFitting, DB.BuiltInCategory.OST_PipeCurves,
            DB.BuiltInCategory.OST_PipeFitting, DB.BuiltInCategory.OST_FlexPipeCurves]


def anchor_tip(inst, mount, pf=None):
    """(direction, depth) of the support end that goes into the structure on purpose (the
    anchor embed written in its stamp), or None. Supports placed before the embed have none."""
    embed_mm = (read_stamp(inst) or {}).get("embed") or 0
    if embed_mm <= 0:
        return None
    if mount == "ceiling" or (mount == "riser" and (pf or {}).get("riser_hang")):
        dirv = DB.XYZ.BasisZ
    elif mount == "floor":
        dirv = DB.XYZ.BasisZ.Negate()
    else:                           # wall: family Y, toward the wall (right when mirrored too)
        y = inst.GetTransform().BasisY
        dirv = DB.XYZ(y.X, y.Y, 0).Normalize()
    return dirv, mm(embed_mm + 1.0)


def _proj_max(solid, dirv):
    """Largest point . dirv over the corners of a solid's box (None when it has no box)."""
    try:
        sb = solid.GetBoundingBox()
        tf = sb.Transform
        lo, hi = sb.Min, sb.Max
        return max(tf.OfPoint(DB.XYZ(x, y, z)).DotProduct(dirv)
                   for x in (lo.X, hi.X) for y in (lo.Y, hi.Y) for z in (lo.Z, hi.Z))
    except Exception:
        return None


def _proj_min(solid, dirv):
    try:
        sb = solid.GetBoundingBox()
        tf = sb.Transform
        lo, hi = sb.Min, sb.Max
        return min(tf.OfPoint(DB.XYZ(x, y, z)).DotProduct(dirv)
                   for x in (lo.X, hi.X) for y in (lo.Y, hi.Y) for z in (lo.Z, hi.Z))
    except Exception:
        return None


def without_anchor(solids, tip):
    """The solids with the anchor end (the last `depth` along `direction`) cut off, as Review
    Supports tests them: that end sits in the slab / beam / wall on purpose and is no clash.
    Returns (solids, sure); sure is False when a solid could not be cut (then it stays whole)."""
    if not tip or not solids:
        return solids, True
    dirv, depth = tip
    tops = [v for v in (_proj_max(s, dirv) for s in solids) if v is not None]
    if not tops:
        return solids, False
    cut = max(tops) - depth
    plane = DB.Plane.CreateByNormalAndOrigin(dirv.Negate(), dirv.Multiply(cut))
    out, sure = [], True
    for s in solids:
        lo, hi = _proj_min(s, dirv), _proj_max(s, dirv)
        if lo is not None and lo >= cut:
            continue                # all of it inside the anchor end
        if hi is not None and hi <= cut:
            out.append(s)
            continue
        try:
            part = DB.BooleanOperationsUtils.CutWithHalfSpace(s, plane)
            if part is not None and part.Volume > 1e-9:
                out.append(part)
        except Exception:
            out.append(s)           # could not cut: test it whole
            sure = False
    return out, sure


class ClashChecker(object):
    """Clash of a support with the structure (and, with `mep=True`, ducts / trays / conduits /
    other pipes). `ignore_ids` (int ids, host model only) are never reported: the pipes of the
    support's own path and its trapeze partners. `tip_of(inst)` -> anchor_tip(...) or None:
    the anchor end that goes into the structure on purpose is left out of the test, as in
    Review Supports."""

    def __init__(self, doc, bbox=None, mep=False, ignore_ids=(), tip_of=None):
        self.doc = doc
        self.tip_of = tip_of
        cats = CLASH_CATS + MEP_CATS if mep else CLASH_CATS
        self.flt = DB.ElementMulticategoryFilter(List[DB.BuiltInCategory](cats))
        self.bbox = bbox
        self.mep = mep
        self.ignore = set(int(i) for i in (ignore_ids or ()))
        self._zone = {}
        self.targets = [(doc, None, u"this model")]
        self.unloaded = []          # links that are not loaded: a clash with them cannot be seen
        for li in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
            if li.GetLinkDocument() is None:
                try:
                    self.unloaded.append(li.Name)
                except Exception:
                    self.unloaded.append(u"a link")
                continue
            if _link_has_structure(li, bbox) or (mep and _link_has_structure(li, bbox, MEP_CATS)):
                ld = li.GetLinkDocument()
                if ld is not None:
                    self.targets.append((ld, li.GetTotalTransform().Inverse, ld.Title))

    def hits(self, inst):
        """['<model>: <category> <type>', ...] for everything the support cuts into."""
        return self.check(inst)[0]

    def box_free(self, inst, offset):
        """Cheap pre-test, no Regenerate: True when the support's current bounding box moved
        by `offset` (XYZ) touches no element box of the cached work zone. A False only means
        'maybe clashing' (boxes are coarse); a True means the real solid test can be skipped
        only for elements outside the box, so callers still run hits() after moving."""
        bb = None
        for el in with_parts(inst):
            b = el.get_BoundingBox(None)
            if b is None:
                continue
            if bb is None:
                bb = [b.Min.X, b.Min.Y, b.Min.Z, b.Max.X, b.Max.Y, b.Max.Z]
            else:
                bb = [min(bb[0], b.Min.X), min(bb[1], b.Min.Y), min(bb[2], b.Min.Z),
                      max(bb[3], b.Max.X), max(bb[4], b.Max.Y), max(bb[5], b.Max.Z)]
        if bb is None:
            return True
        eps = mm(0.3)
        box = DB.BoundingBoxXYZ()
        box.Min = DB.XYZ(bb[0] + offset.X + eps, bb[1] + offset.Y + eps, bb[2] + offset.Z + eps)
        box.Max = DB.XYZ(bb[3] + offset.X - eps, bb[4] + offset.Y - eps, bb[5] + offset.Z - eps)
        own = set(id_int(e.Id) for e in with_parts(inst)) | self.ignore
        for ti, (d, inv, name) in enumerate(self.targets):
            try:
                if ti not in self._zone:
                    self._zone[ti] = _read_zone(d, inv, self.flt, self.bbox)
                ol = _transformed_outline(box, inv)
                for el in _touching(self._zone[ti], ol.MinimumPoint, ol.MaximumPoint):
                    if inv is not None or id_int(el.Id) not in own:
                        return False
            except Exception:
                return False
        return True

    def check(self, inst):
        """(hits, sure). sure is False when the answer cannot be trusted: a link is not
        loaded, the support has no geometry, or reading a model failed. Then an empty
        hit list does not mean the clash is gone."""
        sure = not self.unloaded
        bb = None
        for el in with_parts(inst):        # nested shared parts have their own box
            b = el.get_BoundingBox(None)
            if b is None:
                continue
            if bb is None:
                bb = DB.BoundingBoxXYZ()
                bb.Min, bb.Max = b.Min, b.Max
            else:
                bb.Min = DB.XYZ(min(bb.Min.X, b.Min.X), min(bb.Min.Y, b.Min.Y), min(bb.Min.Z, b.Min.Z))
                bb.Max = DB.XYZ(max(bb.Max.X, b.Max.X), max(bb.Max.Y, b.Max.Y), max(bb.Max.Z, b.Max.Z))
        if bb is None:
            return [], False
        # Shrink overall bbox by 0.3 mm to ignore pure grazing and quickly find candidate elements
        eps = mm(0.3)
        if bb.Max.X - bb.Min.X <= 2 * eps or bb.Max.Y - bb.Min.Y <= 2 * eps or bb.Max.Z - bb.Min.Z <= 2 * eps:
            shrunk = bb
        else:
            shrunk = DB.BoundingBoxXYZ()
            shrunk.Min = DB.XYZ(bb.Min.X + eps, bb.Min.Y + eps, bb.Min.Z + eps)
            shrunk.Max = DB.XYZ(bb.Max.X - eps, bb.Max.Y - eps, bb.Max.Z - eps)

        out = set()
        ss = None   # lazy: only extract 3D solids if a structural element's bbox actually overlaps!
        for ti, (d, inv, name) in enumerate(self.targets):
            try:
                if ti not in self._zone:
                    self._zone[ti] = _read_zone(d, inv, self.flt, self.bbox)
                box = _transformed_outline(shrunk, inv)
                own = (set(id_int(e.Id) for e in with_parts(inst)) | self.ignore) if inv is None else set()
                cands = [el.Id for el in _touching(self._zone[ti], box.MinimumPoint, box.MaximumPoint)
                         if id_int(el.Id) not in own]
                if not cands:
                    continue
                if ss is None:
                    ss = _solids(inst)
                    if not ss:
                        return [], False
                    tip = None
                    if self.tip_of is not None:
                        try:
                            tip = self.tip_of(inst)
                        except Exception:
                            tip = None
                    if tip:
                        ss, cut_ok = without_anchor(ss, tip)
                        sure = sure and cut_ok
                        if not ss:
                            return [], sure
                cand_list = List[DB.ElementId](cands)
                for s in ss:
                    local = s if inv is None else DB.SolidUtils.CreateTransformed(s, inv)
                    for el in DB.FilteredElementCollector(d, cand_list) \
                            .WherePasses(DB.ElementIntersectsSolidFilter(local)):

                        t = d.GetElement(el.GetTypeId())
                        out.add(u"{}: {} {}".format(name, el.Category.Name,
                                                    DB.Element.Name.GetValue(t) if t else u""))
            except Exception:
                sure = False
        return sorted(out), sure


def shift_off_clash(placer, checker, inst, pipe, dist, partners=None, others=(),
                    step=mm(100), max_shift=mm(600), min_gap=mm(150), end_gap=mm(50)):
    """Slide a clashing support along its run (100, 200 ... mm each way, nearest first) until
    it no longer cuts into the structure or a wall. Inside an open transaction.
    `others`: distances of the other supports on the same run (kept `min_gap` away).
    Returns (new dist or None when it stays where it is, clash list at the end)."""
    doc = placer.doc
    hits = checker.hits(inst)
    if not hits:
        return None, []
    line = pipe_line(pipe)
    length = line.Length
    lead_dir = line.Direction
    n = int(round(max_shift / step))
    for k in range(1, n + 1):
        for sign in (1, -1):
            nd = dist + sign * k * step
            if nd < end_gap or nd > length - end_gap:
                continue
            if any(abs(nd - o) < min_gap for o in others):
                continue
            mates = None
            if partners:
                # the other runs must still pass under this support at the new spot
                c = line.GetEndPoint(0) + lead_dir * nd
                mates = []
                for run, _ in partners:
                    res = _cross_point(run, c, lead_dir)
                    if res is not None:
                        mates.append((run, res[0]))
                if len(mates) != len(partners):
                    continue
            placer.adjust(inst, pipe, nd, mates or [])
            doc.Regenerate()
            if not checker.hits(inst):
                return nd, []
    placer.adjust(inst, pipe, dist, partners or [])      # nothing free: put it back
    doc.Regenerate()
    return None, hits