# -*- coding: utf-8 -*-
"""Rod Check window (IronTools dark style, as Review Supports).

  show(doc, uidoc)     modeless: keep working in Revit while it is open.

Lists the pipe supports hung from the ceiling whose clear rod (under the slab / beam, after the
part that goes into it) is shorter than can be built: 30 mm, or 50 mm on fire protection pipes.
A row leaves the list when the support is fixed (Refresh) or approved. Supports whose rod cannot
be told from their shape are listed by family under 'Rod not found'.
Everything that touches Revit runs through an ExternalEvent."""
import time

import System
from System.Windows import Visibility, Thickness, VerticalAlignment, HorizontalAlignment, \
    GridLength, GridUnitType
from System.Windows.Markup import XamlReader
from System.Windows.Controls import Grid, ColumnDefinition, TextBlock, CheckBox, Button, ListBoxItem, \
    StackPanel, RadioButton
from System.Collections.Generic import List

from pyrevit import DB
import irontools_ui as ui
import templatemgr_ui as tmu
import clashmgr_ui as cmu
import hangergen as hg
import hangergen_ui as hui
import rodcheck as rc
import rodscan as rs

TITLE = u"Rod Check"
_brush = tmu._brush
SHORT, APPROVED, NOROD = u"Short rod", u"Approved", u"Rod not found"
TABS = [SHORT, APPROVED, NOROD]
COLS = [34, 130, None, 190, 150, 78, 110]       # px; None = the rest
HEADS = [u"", u"Support", u"Pipe", u"Level", u"Clear rod", u"", u""]

_MAIN = u"""
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        ResizeMode="CanResizeWithGrip" Width="1080" Height="680" MinWidth="900" MinHeight="420"
        WindowStartupLocation="CenterScreen" ShowInTaskbar="True" FontFamily="Segoe UI"
        Title="Rod Check">
  <Window.Resources>__RES__</Window.Resources>
  <Border Margin="14" CornerRadius="22" Background="#0E1525" BorderBrush="#1F2A44" BorderThickness="1">
    <Border.Effect><DropShadowEffect BlurRadius="26" ShadowDepth="0" Opacity="0.55" Color="#000000"/></Border.Effect>
    <Grid Margin="26,18,26,16">
      <Grid.RowDefinitions>
        <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
        <RowDefinition Height="*"/><RowDefinition Height="Auto"/>
      </Grid.RowDefinitions>

      <Grid x:Name="Header" Background="Transparent">
        <Grid.ColumnDefinitions>
          <ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/><ColumnDefinition Width="Auto"/>
        </Grid.ColumnDefinitions>
        <StackPanel VerticalAlignment="Center">
          <TextBlock Text="Rod Check" Foreground="White" FontSize="20" FontWeight="SemiBold"/>
          <TextBlock x:Name="DocName" Foreground="#7F8BA7" FontSize="12.5" Margin="0,3,0,0"/>
        </StackPanel>
        <StackPanel Grid.Column="1" Orientation="Horizontal" VerticalAlignment="Center" Margin="0,0,14,0">
          <Button x:Name="LimitBtn" Style="{StaticResource Chip}" Content="Limits..."
                  ToolTip="Shortest clear rod that can be built. Saved in the model."/>
          <Button x:Name="RefreshBtn" Style="{StaticResource Chip}" Content="Refresh" Margin="0"
                  ToolTip="Check all rods again"/>
        </StackPanel>
        <Button x:Name="CloseBtn" Grid.Column="2" Style="{StaticResource Close}" VerticalAlignment="Top"/>
      </Grid>

      <StackPanel x:Name="Tabs" Grid.Row="1" Orientation="Horizontal" Margin="4,16,0,8"/>

      <Border Grid.Row="2" Style="{StaticResource Card}" Padding="12,8" Margin="0,0,0,10">
        <Grid>
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/><ColumnDefinition Width="Auto"/>
          </Grid.ColumnDefinitions>
          <Grid Margin="0,0,12,0">__SEARCH__</Grid>
          <StackPanel Grid.Column="1" Orientation="Horizontal" VerticalAlignment="Center" Margin="0,0,16,0"
                      ToolTip="Show only what is visible in the view open in Revit now">
            <CheckBox x:Name="ViewChk" Style="{StaticResource Check}" VerticalAlignment="Center"/>
            <TextBlock Text="Active view only" Foreground="#C8D0E2" FontSize="12.5" Margin="8,0,0,0" VerticalAlignment="Center"/>
          </StackPanel>
          <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center">
            <Button x:Name="SelBtn" Style="{StaticResource Chip}" Content="Select in Revit"
                    ToolTip="Select the ticked supports in Revit"/>
            <Button x:Name="BulkBtn" Style="{StaticResource Chip}" Content="Approve ticked" Margin="0"/>
          </StackPanel>
        </Grid>
      </Border>

      <Border Grid.Row="3" Style="{StaticResource Card}" Padding="10,10,6,8">
        <Grid>
          <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/></Grid.RowDefinitions>
          <Grid x:Name="HeadRow" Margin="12,0,22,6"/>
          <ListBox x:Name="Rows" Grid.Row="1" Background="Transparent" BorderThickness="0"
                   ItemContainerStyle="{StaticResource Row}" ScrollViewer.HorizontalScrollBarVisibility="Disabled"
                   HorizontalContentAlignment="Stretch" VirtualizingStackPanel.IsVirtualizing="True"/>
          <TextBlock x:Name="EmptyHint" Grid.Row="1" Foreground="#7F8BA7" FontSize="14" HorizontalAlignment="Center"
                     VerticalAlignment="Center" TextAlignment="Center" TextWrapping="Wrap"/>
        </Grid>
      </Border>

      <Grid Grid.Row="4" Margin="0,12,0,0">
        <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="220"/></Grid.ColumnDefinitions>
        <TextBlock x:Name="Status" Foreground="#7F8BA7" FontSize="12.5" TextWrapping="Wrap" VerticalAlignment="Center"/>
        <Border x:Name="BarTrack" Grid.Column="1" Height="6" CornerRadius="3" Background="#1A2540" Visibility="Hidden"
                VerticalAlignment="Center" Margin="12,0">
          <Border x:Name="BarFill" CornerRadius="3" Background="#8B6CFA" HorizontalAlignment="Left" Width="0"/>
        </Border>
      </Grid>
    </Grid>
  </Border>
</Window>
"""

_window = None


def show(doc, uidoc):
    global _window
    if _window is not None and not _window.closed:
        if _window.doc.IsValidObject and _window.doc.Equals(doc):
            _window.win.Activate()
            return
        _window.win.Close()
    _window = RodWindow(doc)
    _window.win.Show()
    _window.refresh()


def _columns(grid):
    for w in COLS:
        c = ColumnDefinition()
        c.Width = GridLength(1, GridUnitType.Star) if w is None else GridLength(w)
        grid.ColumnDefinitions.Add(c)


def _text(text, color, size=13.0):
    tb = TextBlock()
    tb.Text = text
    tb.Foreground = _brush(color)
    tb.FontSize = size
    tb.VerticalAlignment = VerticalAlignment.Center
    tb.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis
    return tb


def _stack(*lines):
    sp = StackPanel()
    sp.VerticalAlignment = VerticalAlignment.Center
    sp.Margin = Thickness(0, 0, 10, 0)
    for ln in lines:
        sp.Children.Add(ln)
    return sp


def _group_norod(rows):
    """'Rod not found' rows, one per family (the shape rule cannot read that family)."""
    fams = {}
    for r in rows:
        fams.setdefault(r["family"], []).append(r)
    out = []
    for fam in sorted(fams):
        rs_ = fams[fam]
        out.append({"key": u"norod:" + fam, "code": "norod", "family": fam,
                    "ids": [x["id"] for x in rs_], "level": u"", "system": u"", "size": u"",
                    "clear": None, "limit": None, "status": rc.OPEN, "reopened": False})
    return out


class RodWindow(object):

    def __init__(self, doc):
        self.doc = doc
        self.bridge = cmu.Bridge()
        self.bridge.handler.on_error = self._on_error
        self.user = doc.Application.Username or u"?"
        self.rows, self.records = [], {}
        self.ticked = set()
        self.tab = SHORT
        self.in_view = None
        self.closed = self.busy = self.loading = False
        self.summary = u""

        res = tmu._RES + tmu._EXTRA + cmu._STYLES
        self.win = XamlReader.Parse(_MAIN.replace(u"__RES__", res).replace(
            u"__SEARCH__", tmu._search(u"Search", u"Search ID, system, size, level, family...")))
        tmu._owner_to_revit(self.win)
        wa = System.Windows.SystemParameters.WorkArea
        self.win.Height = min(self.win.Height, wa.Height - 8)
        self.win.Width = min(self.win.Width, wa.Width - 8)
        f = self.f = self.win.FindName
        f("DocName").Text = doc.Title

        _columns(f("HeadRow"))
        self.all_chk = CheckBox()
        self.all_chk.Style = self.win.FindResource("Check")
        self.all_chk.ToolTip = u"Tick everything in the list"
        self.all_chk.HorizontalAlignment = HorizontalAlignment.Left
        self.all_chk.Click += self._safe(self._tick_all)
        f("HeadRow").Children.Add(self.all_chk)
        for i, text in enumerate(HEADS):
            if text:
                tb = _text(text, u"#7F8BA7", 12)
                Grid.SetColumn(tb, i)
                f("HeadRow").Children.Add(tb)

        self.tabs = {}
        for name in TABS:
            rb = RadioButton()
            rb.Style = self.win.FindResource("Tab")
            rb.GroupName = u"tabs"
            rb.Content = name
            rb.IsChecked = name == self.tab
            rb.Checked += self._safe(self._set_tab, name)
            f("Tabs").Children.Add(rb)
            self.tabs[name] = rb

        f("Header").MouseLeftButtonDown += self._drag
        f("CloseBtn").Click += lambda s, a: self.win.Close()
        f("RefreshBtn").Click += self._safe(self.refresh)
        f("LimitBtn").Click += self._safe(self._edit_limits)
        f("SelBtn").Click += self._safe(self._select_ticked)
        f("BulkBtn").Click += self._safe(self._bulk)
        f("ViewChk").Click += self._safe(self._toggle_view)
        tmu._hook_search(f("Search"), f("SearchHint"), self.fill)
        self.win.Closed += self._on_closed
        self.fill()

    # ---------------- basics ----------------
    def _safe(self, fn, *args):
        def h(s, a):
            if self.loading:
                return
            try:
                fn(*args)
            except Exception as ex:
                self.status(u"Something went wrong: {}".format(ex), True)
        return h

    def _drag(self, s, a):
        try:
            self.win.DragMove()
        except Exception:
            pass

    def _on_closed(self, s, a):
        self.closed = True

    def _on_error(self, ex, tb):
        self._set_busy(False)
        self.status(u"Something went wrong: {}".format(ex), True)

    def status(self, text, warn=False):
        self.f("Status").Text = text
        self.f("Status").Foreground = tmu.ORANGE if warn else tmu.MUTED

    def _set_busy(self, on):
        self.busy = on
        self.f("BarTrack").Visibility = Visibility.Visible if on else Visibility.Hidden
        self.f("BarFill").Width = 0

    def _run(self, fn):
        """Run fn(uidoc) inside Revit, when this model is the active one."""
        if self.busy:
            self.status(u"The check is still running.", True)
            return

        def job(uiapp):
            if self.closed:
                return
            uidoc = uiapp.ActiveUIDocument
            if not self.doc.IsValidObject:
                self.status(u"The model was closed. Close this window and open it again.", True)
            elif uidoc is None or not uidoc.Document.Equals(self.doc):
                self.status(u"Switch back to '{}' in Revit first.".format(self.doc.Title), True)
            else:
                fn(uidoc)
        self.bridge.run(job)

    # ---------------- the check ----------------
    def refresh(self):
        self.status(u"Checking the rods...")
        self._run(self._scan)

    def _tick(self, i, n, text):
        now = time.time()
        if now - self._last < 0.15:
            return
        self._last = now
        self.f("BarFill").Width = (self.f("BarTrack").ActualWidth or 196) * float(i) / max(n, 1)
        if text:
            self.status(text)
        cmu.pump()

    def _scan(self, uidoc):
        self._last = 0
        self._set_busy(True)
        try:
            self.records = rs.load_records(self.doc)
            rows, stats = rs.scan(self.doc, rs.limits_of(self.records), self._tick)
        finally:
            self._set_busy(False)
        for r in rows:
            r["rec"] = self.records.get(r["key"])
            r["status"], r["reopened"] = rc.status_of(r["rec"], r)
        self.rows = [r for r in rows if r["code"] == "short"] + \
            _group_norod([r for r in rows if r["code"] == "norod"])
        self.ticked &= set(r["key"] for r in self.rows)
        if self.in_view is not None:
            self._read_view(uidoc)
        lim = rs.limits_of(self.records)
        self.summary = u"{} ceiling pipe support(s) checked in {:.1f} s. Limits: {:g} mm, fire {:g} mm.".format(
            stats["checked"], stats["seconds"], lim["general"], lim["fire"])
        if stats.get("failed"):
            self.summary += u" {} support(s) could not be read.".format(stats["failed"])
        self.status(self.summary, bool(stats.get("failed")))
        self.fill()

    # ---------------- the list ----------------
    def _in_tab(self, r, tab):
        if tab == NOROD:
            return r["code"] == "norod"
        if r["code"] != "short":
            return False
        return (r["status"] == rc.APPROVED) == (tab == APPROVED)

    def _visible_rows(self, tab=None):
        tab = tab or self.tab
        words = (self.f("Search").Text or u"").lower().split()
        out = []
        for r in self.rows:
            if not self._in_tab(r, tab):
                continue
            ids = r.get("ids") or [r["id"]]
            if self.in_view is not None and not any(i in self.in_view for i in ids):
                continue
            if words:
                hay = u" ".join([str(i) for i in ids] + [r["family"], r["system"], r["size"],
                                r["level"], (r.get("rec") or {}).get("user") or u""]).lower()
                if not all(w in hay for w in words):
                    continue
            out.append(r)
        return out

    def fill(self):
        self.loading = True
        try:
            for name, rb in self.tabs.items():
                rows = self._visible_rows(name)
                n = sum(len(r["ids"]) for r in rows) if name == NOROD else len(rows)
                rb.Content = u"{} ({})".format(name, n)
            rows = sorted(self._visible_rows(), key=lambda r: (r["clear"] is None, r["clear"]))
            lst = self.f("Rows")
            lst.Items.Clear()
            for r in rows:
                lst.Items.Add(self._row_item(r))
            keys = set(r["key"] for r in rows)
            self.all_chk.IsChecked = bool(keys) and keys <= self.ticked
            self.f("BulkBtn").Content = u"Open ticked again" if self.tab == APPROVED else u"Approve ticked"
            self.f("BulkBtn").Visibility = Visibility.Collapsed if self.tab == NOROD else Visibility.Visible
            hint = self.f("EmptyHint")
            hint.Visibility = Visibility.Collapsed if rows else Visibility.Visible
            if self.busy or not self.summary:
                hint.Text = u"Checking the rods..."
            elif self.tab == SHORT and not self._visible_rows(SHORT):
                hint.Text = u"No short rods."
            else:
                hint.Text = u"Nothing here."
        finally:
            self.loading = False

    def _row_item(self, r):
        g = Grid()
        _columns(g)
        g.Margin = Thickness(0, 4, 0, 4)

        def put(el, col):
            Grid.SetColumn(el, col)
            g.Children.Add(el)

        chk = CheckBox()
        chk.Style = self.win.FindResource("Check")
        chk.VerticalAlignment = VerticalAlignment.Center
        chk.HorizontalAlignment = HorizontalAlignment.Left
        chk.IsChecked = r["key"] in self.ticked
        chk.Click += self._safe(self._tick_row, r, chk)
        put(chk, 0)

        if r["code"] == "norod":
            put(_stack(_text(u"{} support(s)".format(len(r["ids"])), u"#FFFFFF", 13.5)), 1)
            put(_stack(_text(r["family"], u"#E6EAF4"),
                       _text(u"No thin rod reaching the slab in its shape: check it by eye.",
                             u"#7F8BA7", 12)), 2)
            put(self._chip(u"Select", u"Select these supports in Revit", self._zoom, r), 5)
        else:
            put(_stack(_text(str(r["id"]), u"#FFFFFF", 13.5), _text(r["family"], u"#7F8BA7", 11.5)), 1)
            put(_stack(_text(r["system"] or u"(no system)", u"#E6EAF4"),
                       _text(u"{} mm".format(r["size"]) if r["size"] else u"", u"#7F8BA7", 12)), 2)
            put(_stack(_text(r["level"], u"#C8D0E2")), 3)
            lines = [_text(u"{:g} mm".format(r["clear"]), u"#FF9AA8", 14),
                     _text(u"min {:g} mm".format(r["limit"]), u"#7F8BA7", 12)]
            rec = r.get("rec") or {}
            if r["reopened"]:
                lines.append(_text(u"Approved at {:g} mm, changed".format(rec.get("clear") or 0),
                                   u"#F5A524", 11.5))
            elif r["status"] == rc.APPROVED:
                lines.append(_text(rec.get("user") or u"", u"#4ADE80", 11.5))
            put(_stack(*lines), 4)
            put(self._chip(u"Zoom", u"Select it in Revit and zoom to it", self._zoom, r), 5)
            if r["status"] == rc.APPROVED:
                put(self._chip(u"Open again", u"Put it back in the Short rod list",
                               self._set_status, r, rc.OPEN), 6)
            else:
                put(self._chip(u"Approve", u"It can stay like this: take it out of the list",
                               self._set_status, r, rc.APPROVED), 6)

        item = ListBoxItem()
        item.Content = g
        item.MouseDoubleClick += self._safe(self._zoom, r)
        return item

    def _chip(self, text, tip, fn, *args):
        b = Button()
        b.Style = self.win.FindResource("Chip")
        b.Content = text
        b.ToolTip = tip
        b.Margin = Thickness(0)
        b.VerticalAlignment = VerticalAlignment.Center
        b.HorizontalAlignment = HorizontalAlignment.Left
        b.Click += self._safe(fn, *args)
        return b

    # ---------------- filters and ticks ----------------
    def _set_tab(self, name):
        self.tab = name
        self.fill()

    def _tick_row(self, r, chk):
        (self.ticked.add if chk.IsChecked else self.ticked.discard)(r["key"])
        keys = set(x["key"] for x in self._visible_rows())
        self.all_chk.IsChecked = bool(keys) and keys <= self.ticked

    def _tick_all(self):
        keys = set(r["key"] for r in self._visible_rows())
        if self.all_chk.IsChecked:
            self.ticked |= keys
        else:
            self.ticked -= keys
        self.fill()

    def _ticked_rows(self):
        return [r for r in self._visible_rows() if r["key"] in self.ticked]

    def _read_view(self, uidoc):
        try:
            self.in_view = set(hg.id_int(i) for i in DB.FilteredElementCollector(
                self.doc, uidoc.ActiveView.Id).WhereElementIsNotElementType().ToElementIds())
        except Exception:
            self.in_view = set()

    def _toggle_view(self):
        if not self.f("ViewChk").IsChecked:
            self.in_view = None
            self.fill()
            return

        def job(uidoc):
            self._read_view(uidoc)
            self.status(u"Showing what is visible in '{}'.".format(uidoc.ActiveView.Name))
            self.fill()
        self._run(job)

    # ---------------- status ----------------
    def _save(self, rows, status):
        def job(uidoc):
            recs = [rs.make_record(r, self.user, status) for r in rows]
            try:
                rs.save_records(self.doc, recs)
            except Exception as ex:
                self.status(u"Not saved: {}".format(ex), True)
                return
            for r, rec in zip(rows, recs):
                r["rec"] = self.records[r["key"]] = rec
                r["status"], r["reopened"] = rc.status_of(rec, r)
                self.ticked.discard(r["key"])
            self.status(u"{} support(s): {}.".format(len(rows), status) +
                        (u" Synchronize so your colleagues see it." if self.doc.IsWorkshared else u""))
            self.fill()
        self._run(job)

    def _set_status(self, r, status):
        self._save([r], status)

    def _bulk(self):
        rows = [r for r in self._ticked_rows() if r["code"] == "short"]
        if not rows:
            self.status(u"Tick the supports first.", True)
            return
        self._save(rows, rc.OPEN if self.tab == APPROVED else rc.APPROVED)

    def _edit_limits(self):
        now = rs.limits_of(self.records)

        def check(v):
            out = {}
            for k in ("general", "fire"):
                try:
                    out[k] = float((v.get(k) or u"").replace(u",", u"."))
                except Exception:
                    return u"Enter a number in mm."
                if out[k] < 0:
                    return u"Enter 0 mm or more."
            return out
        got = ui.ask_form(
            u"Rod limits", u"Shortest clear rod that can be built", fields=[
                {"key": "general", "label": u"Water, drainage and other pipes", "unit": u"mm",
                 "value": u"{:g}".format(now["general"])},
                {"key": "fire", "label": u"Fire protection pipes", "unit": u"mm",
                 "value": u"{:g}".format(now["fire"])}],
            note=u"Clear rod = from the slab / beam face down to the top of the clamp. "
                 u"Saved in the model for everyone.",
            icon=u"hanger", ok_text=u"Save and check again", validate=check, width=480)
        if not isinstance(got, dict):
            return

        def job(uidoc):
            try:
                rs.save_records(self.doc, [rs.limits_record(got, self.user)], u"Rod Check - limits")
            except Exception as ex:
                self.status(u"Not saved: {}".format(ex), True)
                return
            self._scan(uidoc)
        self._run(job)

    # ---------------- Revit actions ----------------
    def _ids(self, rows):
        out = []
        for r in rows:
            for i in r.get("ids") or [r["id"]]:
                el = self.doc.GetElement(DB.ElementId(i))
                if el is not None:
                    out.append(el.Id)
        return out

    def _zoom(self, r):
        def job(uidoc):
            ids = self._ids([r])
            if not ids:
                self.status(u"It was deleted. Press Refresh to update the list.", True)
                return
            hui.select_ids(uidoc, ids)
            uidoc.ShowElements(List[DB.ElementId](ids))
            self.status(u"{} support(s) selected in Revit.".format(len(ids)))
        self._run(job)

    def _select_ticked(self):
        rows = self._ticked_rows()
        if not rows:
            self.status(u"Tick the supports first.", True)
            return

        def job(uidoc):
            ids = self._ids(rows)
            hui.select_ids(uidoc, ids)
            self.status(u"{} support(s) selected in Revit.".format(len(ids)))
        self._run(job)
