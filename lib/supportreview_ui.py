# -*- coding: utf-8 -*-
"""Review Supports window (IronTools dark style).

  show(doc, uidoc)     modeless: keep working in Revit while it is open. A second click on the
                       button brings the open window to the front.

One list with every support that needs a look (see supportreview.py for the problems). Beside each
one: zoom, re-adjust when it is off its pipe, lock it where it is, a note, and its status:
Open / Postponed / Approved.
Everything that touches Revit runs through an ExternalEvent."""
import datetime
import time

import System
from System.Windows import Visibility, Thickness, VerticalAlignment, HorizontalAlignment, TextWrapping, \
    GridLength, GridUnitType, CornerRadius
from System.Windows.Markup import XamlReader
from System.Windows.Controls import (Grid, ColumnDefinition, TextBlock, CheckBox, Button, ListBoxItem, ComboBox,
                                     StackPanel, Orientation, Border, RadioButton)
from System.Collections.Generic import List

from pyrevit import DB
import irontools_ui as ui
import templatemgr_ui as tmu
import clashmgr_ui as cmu
import hangergen as hg
import hangergen_ui as hui
import supportreview as sr
import clashgone as cg

TITLE = u"Review Supports"
_brush = tmu._brush
ST_COL = {sr.OPEN: u"#FF8FA0", sr.POSTPONED: u"#F5A524", sr.APPROVED: u"#4ADE80"}
RE_COL = {"clash": (u"#33F04461", u"#FF9AA8"), "mep": (u"#3314B8A6", u"#5EEAD4"),
          "gone": (u"#334ADE80", u"#86EFAC"),
          "failed": (u"#33F04461", u"#FF9AA8"),
          "added": (u"#338B6CFA", u"#C9B8FF"), "span": (u"#33F5A524", u"#FFC966"),
          "off": (u"#333B82F6", u"#9CC2FF")}
COLS = [34, 100, None, 220, 104, 92, 78, 136]       # px; None = the rest
HEADS = [u"", u"Support", u"Problem", u"Note", u"", u"", u"", u"Status"]
LOCK, UNLOCK = u"Lock ticked", u"Unlock ticked"
READJUST = u"Re-adjust ticked"
LOCK_TIP = (u"Locked where it is: Re-adjust and Fix Spacing keep it at this place along the pipe "
            u"(its height, size and rod still follow the pipe). Click to unlock.")
UNLOCK_TIP = (u"Lock it where it is now, after you moved it off a clash: Re-adjust and Fix Spacing "
              u"will not take it back (its height, size and rod still follow the pipe).")


def _can_readjust(r):
    """A support off a pipe it still finds: the rows that show the Re-adjust button."""
    return bool(r["support"]) and any(
        x["code"] == "off" and not x["text"].startswith(u"No pipe") for x in r["reasons"])

_MAIN = u"""
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        ResizeMode="CanResizeWithGrip" Width="1260" Height="720" MinWidth="1060" MinHeight="460"
        WindowStartupLocation="CenterScreen" ShowInTaskbar="True" FontFamily="Segoe UI"
        Title="Review Supports">
  <Window.Resources>__RES__</Window.Resources>
  <Border x:Name="Root" Margin="14" CornerRadius="22" Background="#0E1525" BorderBrush="#1F2A44" BorderThickness="1">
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
          <TextBlock Text="Review Supports" Foreground="White" FontSize="20" FontWeight="SemiBold"/>
          <TextBlock x:Name="DocName" Foreground="#7F8BA7" FontSize="12.5" Margin="0,3,0,0"/>
        </StackPanel>
        <StackPanel Grid.Column="1" Orientation="Horizontal" VerticalAlignment="Center" Margin="0,0,14,0">
          <Button x:Name="LimitBtn" Style="{StaticResource Chip}" Content="Span limits..."
                  ToolTip="Longest distance allowed between two supports, by pipe size. Saved in the model."/>
          <Button x:Name="RefreshBtn" Style="{StaticResource Chip}" Content="Refresh" Margin="0"
                  ToolTip="Check all supports again"/>
        </StackPanel>
        <Button x:Name="CloseBtn" Grid.Column="2" Style="{StaticResource Close}" VerticalAlignment="Top"/>
      </Grid>

      <StackPanel x:Name="Tabs" Grid.Row="1" Orientation="Horizontal" Margin="4,16,0,8"/>

      <Border Grid.Row="2" Style="{StaticResource Card}" Padding="12,8" Margin="0,0,0,10">
        <Grid>
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="Auto"/><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/>
            <ColumnDefinition Width="Auto"/>
          </Grid.ColumnDefinitions>
          <ComboBox x:Name="ReasonCombo" Style="{StaticResource Combo}" Width="170"/>
          <Grid Grid.Column="1" Margin="12,0">__SEARCH__</Grid>
          <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center" Margin="0,0,16,0"
                      ToolTip="Show only what is visible in the view open in Revit now">
            <CheckBox x:Name="ViewChk" Style="{StaticResource Check}" VerticalAlignment="Center"/>
            <TextBlock Text="Active view only" Foreground="#C8D0E2" FontSize="12.5" Margin="8,0,0,0" VerticalAlignment="Center"/>
          </StackPanel>
          <StackPanel Grid.Column="3" Orientation="Horizontal" VerticalAlignment="Center">
            <Button x:Name="SelBtn" Style="{StaticResource Chip}" Content="Select in Revit"
                    ToolTip="Select the ticked supports in Revit"/>
            <ComboBox x:Name="BulkCombo" Style="{StaticResource Combo}" Width="170"
                      ToolTip="Give every ticked support the same status, re-adjust them, or lock / unlock them"/>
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
        <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="220"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
        <TextBlock x:Name="Status" Foreground="#7F8BA7" FontSize="12.5" TextWrapping="Wrap" VerticalAlignment="Center"/>
        <Border x:Name="BarTrack" Grid.Column="1" Height="6" CornerRadius="3" Background="#1A2540" Visibility="Hidden"
                VerticalAlignment="Center" Margin="12,0">
          <Border x:Name="BarFill" CornerRadius="3" Background="#8B6CFA" HorizontalAlignment="Left" Width="0"/>
        </Border>
        <Button x:Name="StopBtn" Grid.Column="2" Style="{StaticResource Chip}" Content="Stop" Visibility="Collapsed" Margin="0"/>
      </Grid>
    </Grid>
  </Border>
</Window>
"""

_window = None          # the open window (the button uses a persistent engine)


def show(doc, uidoc):
    global _window
    if _window is not None and not _window.closed:
        if _window.doc.IsValidObject and _window.doc.Equals(doc):
            _window.win.Activate()
            return
        _window.win.Close()
    _window = ReviewWindow(doc, uidoc)
    _window.win.Show()
    _window.refresh()


def _columns(grid):
    for w in COLS:
        c = ColumnDefinition()
        c.Width = GridLength(1, GridUnitType.Star) if w is None else GridLength(w)
        grid.ColumnDefinitions.Add(c)


def _text(text, color, size=13.0, wrap=False):
    tb = TextBlock()
    tb.Text = text
    tb.Foreground = _brush(color)
    tb.FontSize = size
    tb.VerticalAlignment = VerticalAlignment.Center
    if wrap:
        tb.TextWrapping = TextWrapping.Wrap
    return tb


def _local_time(utc):
    try:
        d = datetime.datetime.strptime(utc, "%Y-%m-%dT%H:%M:%S")
        t = System.DateTime(d.year, d.month, d.day, d.hour, d.minute, d.second, System.DateTimeKind.Utc)
        return t.ToLocalTime().ToString("yyyy-MM-dd HH:mm")
    except Exception:
        return u""


class ReviewWindow(object):

    def __init__(self, doc, uidoc, bridge=None):
        self.doc = doc
        self.bridge = bridge or cmu.Bridge()
        self.bridge.handler.on_error = self._on_error
        self.user = doc.Application.Username or u"?"
        self.rows, self.records = [], {}
        self.ticked = set()             # row keys
        self.clashed = {}               # supports with a clash since the window opened (Clash gone)
        self.tab = sr.OPEN
        self.in_view = None             # int ids visible in the active view, when that filter is on
        self.closed = self.busy = self.stop = self.loading = False
        self.summary = u""

        res = tmu._RES + tmu._EXTRA + cmu._STYLES
        self.win = XamlReader.Parse(_MAIN.replace(u"__RES__", res).replace(
            u"__SEARCH__", tmu._search(u"Search", u"Search ID, size, problem, note, name...")))
        tmu._owner_to_revit(self.win)
        wa = System.Windows.SystemParameters.WorkArea
        self.win.Height = min(self.win.Height, wa.Height - 8)
        self.win.Width = min(self.win.Width, wa.Width - 8)
        f = self.f = self.win.FindName
        f("DocName").Text = doc.Title

        cmu._fill_combo(f("ReasonCombo"), [u"All problems"] + [t for _, t in sr.REASONS])
        cmu._fill_combo(f("BulkCombo"), [u"Set ticked to..."] + sr.STATUSES + [READJUST, LOCK, UNLOCK])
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
        for name in sr.STATUSES + [u"All"]:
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
        f("StopBtn").Click += self._safe(self._stop)
        f("SelBtn").Click += self._safe(self._select_ticked)
        f("ReasonCombo").SelectionChanged += self._safe(self.fill)
        f("BulkCombo").SelectionChanged += self._safe(self._bulk)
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
        self.closed = self.stop = True

    def _on_error(self, ex, tb):
        self._set_busy(False)
        self.status(u"Something went wrong: {}".format(ex), True)

    def status(self, text, warn=False):
        self.f("Status").Text = text
        self.f("Status").Foreground = tmu.ORANGE if warn else tmu.MUTED

    def _stop(self):
        self.stop = True
        self.status(u"Stopping...")

    def _set_busy(self, on):
        self.busy = on
        self.stop = self.closed
        self.f("StopBtn").Visibility = Visibility.Visible if on else Visibility.Collapsed
        self.f("BarTrack").Visibility = Visibility.Visible if on else Visibility.Hidden
        self.f("BarFill").Width = 0

    def _run(self, fn):
        """Run fn(uidoc) inside Revit, when this model is the active one."""
        if self.busy:
            self.status(u"The check is still running. Wait for it or press Stop.", True)
            self.fill()
            return

        def job(uiapp):
            if self.closed:
                return
            uidoc = uiapp.ActiveUIDocument
            if not self.doc.IsValidObject:
                self.status(u"The model was closed. Close this window and open it again.", True)
            elif uidoc is None or not uidoc.Document.Equals(self.doc):
                self.status(u"Switch back to '{}' in Revit first.".format(self.doc.Title), True)
                self.fill()
            else:
                fn(uidoc)
        self.bridge.run(job)

    # ---------------- the check ----------------
    def refresh(self):
        self.status(u"Checking the supports...")
        self._run(self._scan)

    def _tick(self, i, n, text):
        now = time.time()
        if self.stop:
            raise sr.Stopped()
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
            self.records = sr.load_records(self.doc)
            scan = sr.Scanner(self.doc, self._tick)
            rows = scan.scan(self.records)
            rows = sr.with_status(rows + self._gone(rows, scan), self.records)
        except sr.Stopped:
            if not self.closed:
                self._set_busy(False)
                self.status(u"The check was stopped. The list was not updated.", True)
            return
        self._set_busy(False)
        self.rows = rows
        self.ticked &= set(r["key"] for r in rows)
        notes = []
        if scan.unloaded:
            notes.append(u"Links not loaded, clashes with them cannot be seen: {}.".format(
                u", ".join(scan.unloaded)))
        elif scan.not_checked:
            notes.append(u"{} support(s) could not be checked for clashes.".format(scan.not_checked))
        if scan.no_run:
            notes.append(u"{} support(s): run not followed, spans not checked.".format(scan.no_run))
        self.summary = u"{} support(s) checked.".format(scan.count)
        # what the tools could not place is logged on this PC only: share it through the model
        fresh = sr.unshared_failed(rows)
        if fresh:
            recs = [sr.make_record(r, self.user) for r in fresh]
            try:
                sr.save_records(self.doc, recs, u"Review Supports - share list")
                for r, rec in zip(fresh, recs):
                    r["rec"] = self.records[r["key"]] = rec
            except Exception:
                notes.append(u"The 'Not placed' items could not be saved in the model.")
        if self.in_view is not None:
            self._read_view(uidoc)
        self.status(u" ".join([self.summary] + notes), bool(notes))
        self.fill()

    def _gone(self, rows, scan):
        """Remember the supports with a clash; put 'Clash gone' on those moved off it and not
        locked yet (memory of this window only). Returns the rows it had to add."""
        cg.remember(rows, self.clashed)
        return cg.mark(rows, self.clashed, scan.checked, scan.unsure, scan.locked,
                       lambda key: self.doc.GetElement(key) is not None)

    # ---------------- the list ----------------
    def _visible_rows(self, any_status=False):
        reason = cmu._combo_val(self.f("ReasonCombo"))
        words = (self.f("Search").Text or u"").lower().split()
        out = []
        for r in self.rows:
            if not any_status and self.tab != u"All" and r["status"] != self.tab:
                continue
            if reason in sr.REASON_TEXT.values() and \
                    reason not in [sr.REASON_TEXT[x["code"]] for x in r["reasons"]]:
                continue
            if self.in_view is not None and not any(hg.id_int(i) in self.in_view for i in r["ids"]):
                continue
            if words:
                rec = r.get("rec") or {}
                hay = u" ".join([str(hg.id_int(i)) for i in r["ids"]] + [r["size"], rec.get("note") or u"",
                                u"locked" if r.get("locked") else u"",
                                rec.get("user") or u""] + [x["text"] for x in r["reasons"]]).lower()
                if not all(w in hay for w in words):
                    continue
            out.append(r)
        return out

    def fill(self):
        self.loading = True
        try:
            shown = self._visible_rows(any_status=True)
            for name, rb in self.tabs.items():
                n = len(shown) if name == u"All" else sum(1 for r in shown if r["status"] == name)
                rb.Content = u"{} ({})".format(name, n)
            rows = self._visible_rows()
            lst = self.f("Rows")
            lst.Items.Clear()
            for r in rows:
                lst.Items.Add(self._row_item(r))
            keys = set(r["key"] for r in rows)
            self.all_chk.IsChecked = bool(keys) and keys <= self.ticked
            hint = self.f("EmptyHint")
            hint.Visibility = Visibility.Collapsed if rows else Visibility.Visible
            if self.busy or not self.summary:
                hint.Text = u"Checking the supports..."
            elif not self.rows:
                hint.Text = u"No problems found."
            else:
                hint.Text = u"Nothing here with these filters."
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

        who = StackPanel()
        who.VerticalAlignment = VerticalAlignment.Center
        for i in r["ids"]:
            who.Children.Add(_text(str(hg.id_int(i)), u"#FFFFFF", 13.5))
        who.Children.Add(_text(r["size"], u"#7F8BA7", 12))
        if r.get("locked"):
            who.Children.Add(_text(u"Locked", u"#F5A524", 11.5))
        put(who, 1)

        why = StackPanel()
        why.VerticalAlignment = VerticalAlignment.Center
        why.Margin = Thickness(0, 0, 12, 0)
        for x in r["reasons"]:
            line = Grid()
            for w in (GridLength(92), GridLength(1, GridUnitType.Star)):
                c = ColumnDefinition()
                c.Width = w
                line.ColumnDefinitions.Add(c)
            line.Margin = Thickness(0, 2, 0, 2)
            back, fore = RE_COL[x["code"]]
            badge = Border()
            badge.Background = _brush(back)
            badge.CornerRadius = CornerRadius(7)
            badge.Padding = Thickness(8, 2, 8, 3)
            badge.HorizontalAlignment = HorizontalAlignment.Left
            badge.VerticalAlignment = VerticalAlignment.Top
            badge.Child = _text(sr.REASON_TEXT[x["code"]], fore, 11.5)
            line.Children.Add(badge)
            tb = _text(x["text"], u"#E6EAF4", 13, wrap=True)
            Grid.SetColumn(tb, 1)
            line.Children.Add(tb)
            why.Children.Add(line)
        put(why, 2)

        rec = r.get("rec") or {}
        note = StackPanel()
        note.VerticalAlignment = VerticalAlignment.Center
        btn = Button()
        btn.Style = self.win.FindResource("Plain")
        btn.HorizontalAlignment = HorizontalAlignment.Left
        btn.Content = _text(rec.get("note") or u"+ Add note", u"#C8D0E2" if rec.get("note") else u"#7F8BA7",
                            12.5, wrap=True)
        btn.ToolTip = u"Write or change the note"
        btn.Click += self._safe(self._edit_note, r)
        note.Children.Add(btn)
        if r["reopened"]:
            note.Children.Add(_text(u"Approved before, new problem since", u"#F5A524", 11.5, wrap=True))
        elif rec.get("user") and (rec.get("note") or r["status"] != sr.OPEN):
            note.Children.Add(_text(u"{}, {}".format(rec["user"], _local_time(rec.get("time"))),
                                    u"#7F8BA7", 11.5, wrap=True))
        note.Margin = Thickness(0, 0, 10, 0)
        put(note, 3)

        if _can_readjust(r):
            put(self._chip(u"Re-adjust", u"Put this support back on its pipe: place, size and rod length",
                           self._readjust, r), 4)
        if r["support"]:
            lk = self._chip(u"Unlock" if r.get("locked") else u"Lock",
                            LOCK_TIP if r.get("locked") else UNLOCK_TIP, self._lock, r)
            if r.get("locked"):
                lk.Foreground = _brush(u"#F5A524")
            put(lk, 5)
        put(self._chip(u"Zoom", u"Select it in Revit and zoom to it", self._zoom, r), 6)

        st = ComboBox()
        st.Style = self.win.FindResource("Combo")
        st.VerticalAlignment = VerticalAlignment.Center
        cmu._fill_combo(st, sr.STATUSES, r["status"])
        st.Foreground = _brush(ST_COL[r["status"]])
        st.SelectionChanged += self._safe(self._pick_status, r, st)
        put(st, 7)

        item = ListBoxItem()
        item.Content = g
        return item

    def _chip(self, text, tip, fn, r):
        b = Button()
        b.Style = self.win.FindResource("Chip")
        b.Content = text
        b.ToolTip = tip
        b.Margin = Thickness(0)
        b.VerticalAlignment = VerticalAlignment.Center
        b.HorizontalAlignment = HorizontalAlignment.Left
        b.Click += self._safe(fn, r)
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
        """Ticked rows of the list as it is now: a filtered out row is never changed unseen."""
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
        if self.busy:
            self.f("ViewChk").IsChecked = False

    # ---------------- status and notes ----------------
    def _save(self, rows, done, status=None, note=None):
        def job(uidoc):
            recs = [sr.make_record(r, self.user, status, note) for r in rows]
            try:
                sr.save_records(self.doc, recs)
            except Exception as ex:
                self.status(u"Not saved: {}".format(ex), True)
                self.fill()
                return
            for r, rec in zip(rows, recs):
                r["rec"] = self.records[r["key"]] = rec
                r["status"], r["reopened"] = sr.status_of(rec, r["reasons"])
                if status:
                    self.ticked.discard(r["key"])
            self.status(done + (u" Synchronize so your colleagues see it." if self.doc.IsWorkshared else u""))
            self.fill()
        self._run(job)

    def _pick_status(self, r, combo):
        value = cmu._combo_val(combo)
        if value and value != r["status"]:
            self._save([r], u"{}: {}.".format(self._name(r), value), status=value)

    def _bulk(self):
        combo = self.f("BulkCombo")
        value = cmu._combo_val(combo)
        if value not in sr.STATUSES + [READJUST, LOCK, UNLOCK]:
            return
        self.loading = True
        combo.SelectedIndex = 0
        self.loading = False
        rows = self._ticked_rows()
        if not rows:
            self.status(u"Tick the supports first.", True)
            return
        if value in (LOCK, UNLOCK):
            rows = [r for r in rows if r["support"]]
            if not rows:
                self.status(u"None of the ticked items is a support.", True)
                return
            self._set_lock(rows, value == LOCK)
            return
        if value == READJUST:
            fit = [r for r in rows if _can_readjust(r)]
            if not fit:
                self.status(u"None of the ticked supports is off its pipe.", True)
                return
            self._readjust_rows(fit, len(rows) - len(fit))
            return
        self._save(rows, u"{} item(s): {}.".format(len(rows), value), status=value)

    def _edit_note(self, r):
        got = ui.ask_form(TITLE, self._name(r), fields=[
            {"key": "note", "label": u"Note", "value": (r.get("rec") or {}).get("note") or u""}],
            icon=u"hanger", ok_text=u"Save", width=520)
        if got is not None:
            self._save([r], u"Note saved.", note=(got.get("note") or u"").strip())

    def _name(self, r):
        return u"Support " + u" - ".join(str(hg.id_int(i)) for i in r["ids"]) if r["support"] or \
            len(r["ids"]) > 1 else u"Element {}".format(hg.id_int(r["ids"][0]))

    def _edit_limits(self):
        now = sr.limits_of(self.records)

        def check(v):
            out = {}
            for k in ("small", "big"):
                try:
                    out[k] = float((v.get(k) or u"").replace(u",", u"."))
                except Exception:
                    return u"Enter a number in mm."
                if out[k] < 300:
                    return u"Enter 300 mm or more."
            return out
        got = ui.ask_form(
            u"Span limits", u"Longest distance between two supports", fields=[
                {"key": "small", "label": u"Up to DN 32 (1 1/4 in)", "unit": u"mm",
                 "value": u"{:g}".format(now["small"]), "hint": u"NFPA 13 steel pipe: 12 ft = 3660 mm"},
                {"key": "big", "label": u"DN 40 (1 1/2 in) and larger", "unit": u"mm",
                 "value": u"{:g}".format(now["big"]), "hint": u"NFPA 13 steel pipe: 15 ft = 4570 mm"}],
            note=u"Use the values of your project if they are stricter. Saved in the model for everyone.",
            icon=u"hanger", ok_text=u"Save and check again", validate=check, width=480)
        if not isinstance(got, dict):
            return

        def job(uidoc):
            rec = sr.limits_record(got, self.user)
            try:
                sr.save_records(self.doc, [rec], u"Review Supports - span limits")
            except Exception as ex:
                self.status(u"Not saved: {}".format(ex), True)
                return
            self._scan(uidoc)
        self._run(job)

    # ---------------- Revit actions ----------------
    def _alive(self, rows):
        return [i for r in rows for i in r["ids"] if self.doc.GetElement(i) is not None]

    def _zoom(self, r):
        def job(uidoc):
            ids = self._alive([r])
            if not ids:
                self.status(u"It was deleted. Press Refresh to update the list.", True)
                return
            hui.select_ids(uidoc, ids)
            uidoc.ShowElements(List[DB.ElementId](ids))
            self.status(u"{} is selected in Revit.".format(self._name(r)))
        self._run(job)

    def _select_ticked(self):
        rows = self._ticked_rows()
        if not rows:
            self.status(u"Tick the supports first.", True)
            return

        def job(uidoc):
            ids = self._alive(rows)
            hui.select_ids(uidoc, ids)
            self.status(u"{} element(s) selected in Revit.".format(len(set(hg.id_int(i) for i in ids))))
        self._run(job)

    def _lock(self, r):
        self._set_lock([r], not r.get("locked"))

    def _set_lock(self, rows, on):
        def job(uidoc):
            hangers, live = [], []
            for r in rows:
                h = self.doc.GetElement(r["ids"][0])
                if h is not None:
                    hangers.append(h)
                    live.append(r)
            if not hangers:
                self.status(u"It was deleted. Press Refresh to update the list.", True)
                return
            try:
                n, problems = sr.set_lock(self.doc, hangers, on)
            except Exception as ex:
                self.status(u"Not {}. {}".format(u"locked" if on else u"unlocked", ex), True)
                return
            bad = set(p.split(u":", 1)[0] for p in problems)
            done_rows = [r for r in live if str(hg.id_int(r["ids"][0])) not in bad]
            for r in done_rows:
                r["locked"] = on
                if on:
                    self.ticked.discard(r["key"])
            if on:
                cg.drop(self.rows, done_rows, self.clashed)     # its 'Clash gone' is answered
                for r in done_rows:
                    if r in self.rows:
                        r["status"], r["reopened"] = sr.status_of(r.get("rec"), r["reasons"])
            self.fill()
            what = self._name(live[0]) if len(live) == 1 else u"{} support(s)".format(n)
            if on:
                done = u"{} is locked where it is. Re-adjust keeps this place and still follows the " \
                       u"pipe height. Ctrl+Z undoes it.".format(what)
            else:
                done = u"{} is unlocked. Ctrl+Z undoes it.".format(what)
            if problems:
                self.status((done + u" " if n else u"") + u"Not changed: " + u"; ".join(problems), True)
            else:
                self.status(done + (u" Synchronize so your colleagues see it." if self.doc.IsWorkshared else u""))
        self._run(job)

    def _readjust(self, r):
        self._readjust_rows([r], 0)

    def _readjust_rows(self, rows, skipped):
        """Re-adjust supports in one transaction (one Ctrl+Z), then check them again."""
        def job(uidoc):
            hangers, live = [], []
            for r in rows:
                h = self.doc.GetElement(r["ids"][0])
                if h is not None:
                    hangers.append(h)
                    live.append(r)
            if not hangers:
                self.status(u"It was deleted. Press Refresh to update the list.", True)
                return
            try:
                n, problems = sr.readjust(self.doc, hangers)
            except Exception as ex:
                self.status(u"Not re-adjusted, nothing changed. {}".format(ex), True)
                return
            scan = sr.Scanner(self.doc)
            found = scan.recheck(hangers)
            for h, r in zip(hangers, live):
                r["reasons"] = found.get(h.UniqueId, []) + [x for x in r["reasons"] if x["code"] == "failed"]
            for r in self._gone(live, scan):      # every checked support has a row here: none
                r["rec"] = self.records.get(r["key"])
                r["status"], r["reopened"] = sr.status_of(r["rec"], r["reasons"])
                self.rows.append(r)
            for r in live:
                if r["reasons"]:
                    r["status"], r["reopened"] = sr.status_of(r["rec"], r["reasons"])
                else:
                    self.rows.remove(r)
                    self.ticked.discard(r["key"])
            self.fill()
            if len(live) == 1 and not skipped:
                if problems:
                    self.status(u"Not re-adjusted. {}".format(u"; ".join(problems)), True)
                else:
                    self.status(u"{} is back on its pipe. Ctrl+Z undoes it.".format(self._name(live[0])))
                return
            done = u"{} support(s) re-adjusted. Ctrl+Z undoes them all.".format(n)
            if skipped:
                done += u" {} ticked item(s) skipped: not off their pipe.".format(skipped)
            if problems:
                self.status(done + u" Not changed: " + u"; ".join(problems), True)
            else:
                self.status(done + (u" Synchronize so your colleagues see it." if self.doc.IsWorkshared else u""))
        self._run(job)
