# -*- coding: utf-8 -*-
"""IronTools dark UI: modern dialogs for IronTools buttons.

ask_number(...)   -> float or None   (input card with validation)
ask_form(...)     -> dict or None    (several fields + toggle switches)
show_result(...)  -> None            (success / warning / error card)
alert(...)        -> None            (short message card)
"""

# ---------------------------------------------------------------
# Dark "card" style dialogs built with WPF (XAML), used instead of
# pyRevit's default forms.alert / ask_for_string.
# Status colours:
#   success -> green check
#   warning -> amber "!"   (finished, but something was skipped)
#   error   -> red  "x"    (nothing / not everything worked)
#   info    -> purple       (input dialogs)
# ---------------------------------------------------------------

import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
clr.AddReference("System.Xaml")

from System.Windows import Visibility, Thickness, FontWeights
from System.Windows.Markup import XamlReader
from System.Windows.Input import Key
from System.Windows.Controls import Button
from System.Windows.Interop import WindowInteropHelper

# ---------- colour palette ----------
STATUS = {
    "success": {"color": "#22C55E", "soft": "#1A22C55E",
                "path": "M15,27 L23,35 L38,18", "label": "Done"},
    "warning": {"color": "#F5A524", "soft": "#1AF5A524",
                "path": "M26,15 L26,29 M26,36 L26,37", "label": "Done with notes"},
    "error":   {"color": "#F04461", "soft": "#1AF04461",
                "path": "M18,18 L34,34 M34,18 L18,34", "label": "Failed"},
    "lift":    {"color": "#8B6CFA", "soft": "#268B6CFA",
                "path": "M26,37 L26,16 M17,25 L26,16 L35,25", "label": ""},
    "height":  {"color": "#8B6CFA", "soft": "#268B6CFA",
                "path": "M16,14 L36,14 M26,38 L26,21 M18,29 L26,21 L34,29", "label": ""},
    "route":   {"color": "#8B6CFA", "soft": "#268B6CFA",
                "path": "M15,38 L15,25 L31,25 L31,14 M26,19 L31,14 L36,19", "label": ""},
    "branch":  {"color": "#8B6CFA", "soft": "#268B6CFA",
                "path": "M13,30 L39,30 M26,30 L26,14 M21,19 L26,14 L31,19", "label": ""},
    "settings": {"color": "#8B6CFA", "soft": "#268B6CFA",
                 "path": "M14,18 L38,18 M14,26 L38,26 M14,34 L38,34 M20,15 L20,21 M32,23 L32,29 M24,31 L24,37",
                 "label": ""},
    "sprinkler": {"color": "#8B6CFA", "soft": "#268B6CFA",
                  "path": "M14,14 L38,14 M26,14 L26,25 M20,25 L32,25 M19,31 L16,37 M26,31 L26,38 M33,31 L36,37",
                  "label": ""},
    "template": {"color": "#8B6CFA", "soft": "#268B6CFA",
                 "path": "M14,15 L38,15 L38,37 L14,37 Z M14,22 L38,22 M22,22 L22,37",
                 "label": ""},
    "hanger":  {"color": "#8B6CFA", "soft": "#268B6CFA",
                "path": "M14,12 L38,12 M26,12 L26,22 M17,22 L35,22 M17,22 L17,29 A9,9 0 0 0 35,29 L35,22",
                "label": ""},
    "tag":     {"color": "#8B6CFA", "soft": "#268B6CFA",
                "path": "M13,38 L22,29 L39,29 M26,15 L39,15 M26,22 L39,22",
                "label": ""},
}


def _esc(text):
    """Escape text for XAML."""
    text = u"{}".format(text)
    return (text.replace(u"&", u"&amp;").replace(u"<", u"&lt;")
                .replace(u">", u"&gt;").replace(u'"', u"&quot;"))


# ---------- shared window shell (styles + card) ----------
_SHELL = u"""
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        ResizeMode="NoResize" SizeToContent="WidthAndHeight"
        WindowStartupLocation="CenterScreen" ShowInTaskbar="False" Topmost="True"
        FontFamily="Segoe UI" Title="__TITLE__">
  <Window.Resources>
    <Style x:Key="Primary" TargetType="Button">
      <Setter Property="Foreground" Value="White"/>
      <Setter Property="FontSize" Value="14"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="MinWidth" Value="120"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" CornerRadius="21" Padding="24,10">
              <Border.Background>
                <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                  <GradientStop Color="#7457F5" Offset="0"/>
                  <GradientStop Color="#A06CFB" Offset="1"/>
                </LinearGradientBrush>
              </Border.Background>
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Opacity" Value="0.85"/>
              </Trigger>
              <Trigger Property="IsPressed" Value="True">
                <Setter TargetName="bd" Property="Opacity" Value="0.7"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Ghost" TargetType="Button">
      <Setter Property="Foreground" Value="#9AA6C1"/>
      <Setter Property="FontSize" Value="14"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="MinWidth" Value="100"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" CornerRadius="21" Padding="22,10" Background="#1A2540">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#23304F"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Chip" TargetType="Button">
      <Setter Property="Foreground" Value="#C9B8FF"/>
      <Setter Property="FontSize" Value="12"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Margin" Value="0,0,8,0"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" CornerRadius="12" Padding="12,5" Background="#1F1B3A"
                    BorderBrush="#3A2F72" BorderThickness="1">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#2C2456"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Pick" TargetType="RadioButton">
      <Setter Property="Foreground" Value="#C9B8FF"/>
      <Setter Property="FontSize" Value="12.5"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Margin" Value="0,0,8,8"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="RadioButton">
            <Border x:Name="bd" CornerRadius="12" Padding="12,6" Background="#1F1B3A"
                    BorderBrush="#3A2F72" BorderThickness="1">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#2C2456"/>
              </Trigger>
              <Trigger Property="IsChecked" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#7457F5"/>
                <Setter TargetName="bd" Property="BorderBrush" Value="#A06CFB"/>
                <Setter Property="Foreground" Value="White"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Toggle" TargetType="CheckBox">
      <Setter Property="Foreground" Value="#C8D0E2"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="CheckBox">
            <Grid Background="Transparent">
              <Grid.ColumnDefinitions>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="Auto"/>
              </Grid.ColumnDefinitions>
              <ContentPresenter VerticalAlignment="Center" Margin="0,0,16,0"/>
              <Border x:Name="track" Grid.Column="1" Width="42" Height="24" CornerRadius="12"
                      Background="#26324D" VerticalAlignment="Center">
                <Ellipse x:Name="knob" Width="18" Height="18" Fill="#8B97B0"
                         HorizontalAlignment="Left" Margin="3,0,0,0"/>
              </Border>
            </Grid>
            <ControlTemplate.Triggers>
              <Trigger Property="IsChecked" Value="True">
                <Setter TargetName="track" Property="Background" Value="#7457F5"/>
                <Setter TargetName="knob" Property="HorizontalAlignment" Value="Right"/>
                <Setter TargetName="knob" Property="Margin" Value="0,0,3,0"/>
                <Setter TargetName="knob" Property="Fill" Value="#FFFFFF"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Close" TargetType="Button">
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" Width="30" Height="30" CornerRadius="15" Background="Transparent">
              <Path Data="M10,10 L20,20 M20,10 L10,20" Stroke="#6B7896" StrokeThickness="2"
                    StrokeStartLineCap="Round" StrokeEndLineCap="Round"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#1A2540"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
  </Window.Resources>

  <Border x:Name="Root" Margin="18" CornerRadius="26" Background="#0E1525"
          BorderBrush="#1F2A44" BorderThickness="1">
    <Border.Effect>
      <DropShadowEffect BlurRadius="28" ShadowDepth="0" Opacity="0.6" Color="#000000"/>
    </Border.Effect>
    <StackPanel Margin="28,22,28,24" Width="__WIDTH__">

      <!-- header: icon badge + title + close -->
      <Grid>
        <Grid.ColumnDefinitions>
          <ColumnDefinition Width="Auto"/>
          <ColumnDefinition Width="*"/>
          <ColumnDefinition Width="Auto"/>
        </Grid.ColumnDefinitions>
        <Border Width="52" Height="52" CornerRadius="17" Background="__SOFT__">
          <Canvas Width="52" Height="52">
            <Path Data="__ICON__" Stroke="__COLOR__" StrokeThickness="3.4"
                  StrokeStartLineCap="Round" StrokeEndLineCap="Round" StrokeLineJoin="Round"/>
          </Canvas>
        </Border>
        <StackPanel Grid.Column="1" Margin="16,2,0,0" VerticalAlignment="Center">
          <TextBlock Text="__TITLE__" Foreground="White" FontSize="19" FontWeight="SemiBold"/>
          <TextBlock Text="__SUBTITLE__" Foreground="__SUBCOLOR__" FontSize="12.5" Margin="0,3,0,0"
                     TextWrapping="Wrap"/>
        </StackPanel>
        <Button x:Name="CloseBtn" Grid.Column="2" Style="{StaticResource Close}"
                VerticalAlignment="Top" IsCancel="True"/>
      </Grid>

      __BODY__

    </StackPanel>
  </Border>
</Window>
"""


def _rows_xaml(rows):
    """Info card: list of (label, value)."""
    if not rows:
        return u""
    items = []
    for i, (label, value) in enumerate(rows):
        top = u"0" if i == 0 else u"10"
        items.append(
            u'<Grid Margin="0,{t},0,0"><Grid.ColumnDefinitions><ColumnDefinition Width="Auto"/>'
            u'<ColumnDefinition Width="*"/></Grid.ColumnDefinitions>'
            u'<TextBlock Text="{l}" Foreground="#7F8BA7" FontSize="12.5"/>'
            u'<TextBlock Grid.Column="1" Text="{v}" Foreground="#E6EAF4" FontSize="12.5" '
            u'FontWeight="SemiBold" TextAlignment="Right" TextWrapping="Wrap" Margin="16,0,0,0"/>'
            u'</Grid>'.format(t=top, l=_esc(label), v=_esc(value)))
    return (u'<Border Margin="0,20,0,0" CornerRadius="16" Background="#151F35" Padding="18,14">'
            u'<StackPanel>{}</StackPanel></Border>'.format(u"".join(items)))


def _stats_xaml(stats, accent):
    """Stat tiles: list of (value, label)."""
    if not stats:
        return u""
    tiles = []
    for i, (value, label) in enumerate(stats):
        margin = u"0,0,0,0" if i == len(stats) - 1 else u"0,0,10,0"
        color = accent if i == 0 else u"#FFFFFF"
        tiles.append(
            u'<Border Margin="{m}" CornerRadius="16" Background="#151F35" Padding="14,14">'
            u'<StackPanel><TextBlock Text="{v}" Foreground="{c}" FontSize="22" FontWeight="Bold"/>'
            u'<TextBlock Text="{l}" Foreground="#7F8BA7" FontSize="12" Margin="0,2,0,0"/>'
            u'</StackPanel></Border>'.format(m=margin, v=_esc(value), l=_esc(label), c=color))
    return (u'<UniformGrid Rows="1" Columns="{n}" Margin="0,20,0,0">{t}</UniformGrid>'
            .format(n=len(stats), t=u"".join(tiles)))


def _details_xaml(details):
    """Small note lines under the tiles."""
    if not details:
        return u""
    lines = u"".join(
        u'<TextBlock Text="{}" Foreground="#9AA6C1" FontSize="12.5" TextWrapping="Wrap" '
        u'Margin="0,6,0,0"/>'.format(_esc(u"•  " + d)) for d in details)
    return u'<StackPanel Margin="2,14,0,0">{}</StackPanel>'.format(lines)


def _build(title, subtitle, icon_key, body, width=380, subcolor=u"#7F8BA7"):
    st = STATUS[icon_key]
    xaml = (_SHELL.replace(u"__TITLE__", _esc(title))
                  .replace(u"__SUBTITLE__", _esc(subtitle or u""))
                  .replace(u"__SUBCOLOR__", subcolor)
                  .replace(u"__WIDTH__", str(width))
                  .replace(u"__SOFT__", st["soft"])
                  .replace(u"__COLOR__", st["color"])
                  .replace(u"__ICON__", st["path"])
                  .replace(u"__BODY__", body))
    win = XamlReader.Parse(xaml)

    # Keep the dialog on top of Revit
    try:
        from pyrevit import HOST_APP
        WindowInteropHelper(win).Owner = HOST_APP.proc_window
    except Exception:
        pass

    # Drag the card with the mouse
    def _drag(sender, args):
        try:
            win.DragMove()
        except Exception:
            pass
    win.FindName("Root").MouseLeftButtonDown += _drag
    win.FindName("CloseBtn").Click += lambda s, a: win.Close()
    return win


# =================================================================
# Public: input dialog
# =================================================================
def ask_number(title, subtitle=u"", rows=None, default=u"", unit=u"mm",
               label=u"Value", hint=u"", chips=None, icon=u"lift",
               ok_text=u"Apply", allow_zero=True):
    """Show a dark input card and return the typed number (float), or None if cancelled.

    rows  : list of (label, value) shown in an info card
    chips : list of quick values (strings) the user can click to fill the box
    """
    chips_xaml = u""
    if chips:
        chips_xaml = u'<WrapPanel x:Name="Chips" Margin="0,12,0,0"/>'

    body = _rows_xaml(rows) + (
        u'<TextBlock Text="{lbl}" Foreground="#9AA6C1" FontSize="12.5" Margin="2,20,0,8"/>'
        u'<Border x:Name="InputBox" CornerRadius="16" Background="#151F35" BorderBrush="#7457F5" '
        u'BorderThickness="1.5" Padding="18,8">'
        u'<Grid><Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/>'
        u'</Grid.ColumnDefinitions>'
        u'<TextBox x:Name="ValueBox" Background="Transparent" BorderThickness="0" Foreground="White" '
        u'CaretBrush="White" FontSize="24" FontWeight="SemiBold" VerticalContentAlignment="Center" '
        u'SelectionBrush="#7457F5"/>'
        u'<TextBlock Grid.Column="1" Text="{unit}" Foreground="#8B6CFA" FontSize="15" '
        u'FontWeight="SemiBold" VerticalAlignment="Center" Margin="10,0,0,0"/></Grid></Border>'
        u'<TextBlock x:Name="HintText" Text="{hint}" Foreground="#6B7896" FontSize="12" '
        u'Margin="2,8,0,0" TextWrapping="Wrap"/>'
        u'<TextBlock x:Name="ErrorText" Foreground="#F04461" FontSize="12" Margin="2,4,0,0" '
        u'Visibility="Collapsed" TextWrapping="Wrap"/>'
        u'{chips}'
        u'<StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">'
        u'<Button x:Name="CancelBtn" Style="{{StaticResource Ghost}}" Content="Cancel" Margin="0,0,10,0"/>'
        u'<Button x:Name="OkBtn" Style="{{StaticResource Primary}}" Content="{ok}" IsDefault="True"/>'
        u'</StackPanel>'
    ).format(lbl=_esc(label), unit=_esc(unit), hint=_esc(hint), chips=chips_xaml, ok=_esc(ok_text))

    win = _build(title, subtitle, icon, body)
    box = win.FindName("ValueBox")
    err = win.FindName("ErrorText")
    state = {"value": None}

    box.Text = u"{}".format(default)

    # Quick-value chips
    if chips:
        panel = win.FindName("Chips")
        style = win.FindResource("Chip")
        for c in chips:
            b = Button()
            b.Content = u"{} {}".format(c, unit)
            b.Style = style
            b.Tag = c

            def _fill(sender, args):
                box.Text = u"{}".format(sender.Tag).replace(u"+", u"")
                box.Focus()
                box.SelectAll()
            b.Click += _fill
            panel.Children.Add(b)

    def _ok(sender, args):
        text = (box.Text or u"").strip().replace(u",", u".")
        try:
            value = float(text)
        except Exception:
            err.Text = u"Please enter a valid number."
            err.Visibility = Visibility.Visible
            box.Focus()
            box.SelectAll()
            return
        if not allow_zero and value == 0:
            err.Text = u"The value cannot be zero."
            err.Visibility = Visibility.Visible
            return
        state["value"] = value
        win.Close()

    def _changed(sender, args):
        err.Visibility = Visibility.Collapsed

    win.FindName("OkBtn").Click += _ok
    win.FindName("CancelBtn").Click += lambda s, a: win.Close()
    box.TextChanged += _changed

    def _loaded(sender, args):
        box.Focus()
        box.SelectAll()
    win.Loaded += _loaded

    win.ShowDialog()
    return state["value"]


# =================================================================
# Public: choice dialog (chip groups + optional number fields)
# =================================================================
_DARK_SCROLL = u"""<ScrollViewer.Resources><Style TargetType="ScrollBar">
  <Setter Property="Width" Value="8"/><Setter Property="MinWidth" Value="8"/>
  <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="ScrollBar">
    <Border Background="#0E1525" CornerRadius="4"><Track x:Name="PART_Track" IsDirectionReversed="True">
      <Track.Thumb><Thumb><Thumb.Template><ControlTemplate TargetType="Thumb">
        <Border x:Name="th" CornerRadius="4" Background="#3A4A6B" MinHeight="30"/>
        <ControlTemplate.Triggers><Trigger Property="IsMouseOver" Value="True">
          <Setter TargetName="th" Property="Background" Value="#7457F5"/></Trigger></ControlTemplate.Triggers>
      </ControlTemplate></Thumb.Template></Thumb></Track.Thumb></Track></Border>
  </ControlTemplate></Setter.Value></Setter></Style></ScrollViewer.Resources>"""


_CARD_STYLE = u"""<Style xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
    xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="RadioButton">
  <Setter Property="Cursor" Value="Hand"/>
  <Setter Property="Margin" Value="0,0,8,8"/>
  <Setter Property="Width" Value="92"/>
  <Setter Property="Height" Value="130"/>
  <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="RadioButton">
    <Border x:Name="bd" CornerRadius="12" Background="#101A2E" BorderBrush="#26324D"
            BorderThickness="2" Padding="4,5,4,4">
      <ContentPresenter/>
    </Border>
    <ControlTemplate.Triggers>
      <Trigger Property="IsMouseOver" Value="True">
        <Setter TargetName="bd" Property="Background" Value="#1B2745"/>
        <Setter TargetName="bd" Property="BorderBrush" Value="#5B47C9"/>
      </Trigger>
      <Trigger Property="IsChecked" Value="True">
        <Setter TargetName="bd" Property="Background" Value="#2A2158"/>
        <Setter TargetName="bd" Property="BorderBrush" Value="#A06CFB"/>
      </Trigger>
    </ControlTemplate.Triggers>
  </ControlTemplate></Setter.Value></Setter>
</Style>"""

_NS = (u'xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" '
       u'xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"')


def _load_image(path):
    """Bitmap of a picture file (the file is not kept open), or None."""
    if not path:
        return None
    try:
        from System import Uri
        from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption, BitmapCreateOptions
        bmp = BitmapImage()
        bmp.BeginInit()
        bmp.CacheOption = BitmapCacheOption.OnLoad
        bmp.CreateOptions = BitmapCreateOptions.IgnoreImageCache
        bmp.UriSource = Uri(path)
        bmp.EndInit()
        bmp.Freeze()
        return bmp
    except Exception:
        return None


def _picture_xaml(size):
    """Picture slot: the image, over a plain hanger drawing used when there is no image."""
    return (u'<Grid Width="{s}" Height="{s}" HorizontalAlignment="Center">'
            u'<Viewbox x:Name="Blank" Margin="{m}"><Canvas Width="52" Height="52">'
            u'<Path Data="{d}" Stroke="#52607F" StrokeThickness="2.6" StrokeStartLineCap="Round" '
            u'StrokeEndLineCap="Round" StrokeLineJoin="Round"/></Canvas></Viewbox>'
            u'<Image x:Name="Pic" Stretch="Uniform" RenderOptions.BitmapScalingMode="HighQuality"/>'
            u'</Grid>').format(s=size, m=size // 6, d=STATUS["hanger"]["path"])


def _set_picture(root, bmp):
    if bmp is not None:
        root.FindName("Pic").Source = bmp
        root.FindName("Blank").Visibility = Visibility.Collapsed


def _gallery_card(opt, style, group_name):
    """One picture card (RadioButton) with a large preview when the mouse rests on it."""
    from System.Windows.Controls import RadioButton, ToolTip, ToolTipService
    bmp = _load_image(opt.get("image"))
    # a card the user added gets a small x in its corner (removes the card, see ask_choices)
    remove_xaml = (
        u'<Button x:Name="Del" HorizontalAlignment="Right" VerticalAlignment="Top" '
        u'Margin="0,-3,-1,0" Width="20" Height="20" Cursor="Hand" ToolTip="Remove this card">'
        u'<Button.Template><ControlTemplate TargetType="Button">'
        u'<Border x:Name="b" CornerRadius="10" Background="#2B1730" BorderBrush="#6B2F4A" '
        u'BorderThickness="1"><Path Data="M6,6 L12,12 M12,6 L6,12" Stroke="#F04461" '
        u'StrokeThickness="1.8" StrokeStartLineCap="Round" StrokeEndLineCap="Round" '
        u'HorizontalAlignment="Center" VerticalAlignment="Center" Width="18" Height="18"/>'
        u'</Border><ControlTemplate.Triggers><Trigger Property="IsMouseOver" Value="True">'
        u'<Setter TargetName="b" Property="Background" Value="#5A1E33"/></Trigger>'
        u'</ControlTemplate.Triggers></ControlTemplate></Button.Template></Button>'
        if opt.get("removable") else u"")
    card = XamlReader.Parse(
        u'<Grid {ns}><StackPanel>{pic}<TextBlock Text="{t}" Foreground="#E6EAF4" FontSize="11.5" '
        u'TextAlignment="Center" TextWrapping="Wrap" TextTrimming="CharacterEllipsis" '
        u'MaxHeight="31" Margin="0,3,0,0"/>'
        u'<TextBlock Text="{b}" Foreground="#8B7BD8" FontSize="10" TextAlignment="Center"/>'
        u'</StackPanel>{x}</Grid>'.format(ns=_NS, pic=_picture_xaml(68), t=_esc(opt["text"]),
                                          b=_esc(opt.get("badge", u"")), x=remove_xaml))
    _set_picture(card, bmp)
    rb = RadioButton()
    rb.Style = style
    rb.GroupName = group_name
    rb.Content = card

    tip_body = XamlReader.Parse(
        u'<Border {ns} CornerRadius="16" Background="#151F35" BorderBrush="#5B47C9" '
        u'BorderThickness="1.3" Padding="16,14"><StackPanel Width="210">{pic}'
        u'<TextBlock Text="{t}" Foreground="White" FontSize="13.5" FontWeight="SemiBold" '
        u'TextWrapping="Wrap" Margin="0,8,0,0"/><TextBlock Text="{d}" Foreground="#9AA6C1" '
        u'FontSize="12" TextWrapping="Wrap" Margin="0,3,0,0"/></StackPanel></Border>'
        .format(ns=_NS, pic=_picture_xaml(200), t=_esc(opt.get("title") or opt["text"]),
                d=_esc(opt.get("tip", u""))))
    _set_picture(tip_body, bmp)
    tip = ToolTip()
    tip.Content = tip_body
    tip.Padding = Thickness(0)
    tip.BorderThickness = Thickness(0)
    from System.Windows.Media import Brushes
    tip.Background = Brushes.Transparent
    rb.ToolTip = tip
    ToolTipService.SetInitialShowDelay(rb, 350)
    ToolTipService.SetShowDuration(rb, 60000)
    return rb


def ask_choices(title, subtitle=u"", groups=None, fields=None, rows=None, note=u"",
                icon=u"tag", ok_text=u"OK", width=460, columns=1, max_height=430):
    """Dark dialog with groups of single-choice chips. Returns a dict, or None if cancelled.

    groups : list of dicts {key, label, options: [(value, text), ...], value (opt)}
             -> result[key] = the chosen value (any Python object)
             A picture gallery (full width) when the group has "cards":
             cards   : [{value, text, badge, image, tag, title, tip, removable}, ...]
             on_remove : callable(value, owner window) -> True when removed; cards with
                       "removable" get an x that calls it and then drop out of the gallery
             filters : [(tag, text), ...] buttons above the cards that show one tag only
             options : extra chips under the cards (same single choice as the cards)
    fields : list of dicts {key, label, value, unit (opt), hint (opt)}
             -> result[key] = float (dialog stays open until every field is a number)
    Any group / field can have "show_for": (other group key, [values]): it is only shown while
    that other group has one of those values.
    columns: show the group cards in this many columns (wide dialogs)
    """
    groups = groups or []
    fields = fields or []
    columns = max(1, int(columns or 1))

    # --- groups (each group is its own card; _arrange puts the visible ones in the grid) ---
    group_parts = []
    for gi, grp in enumerate(groups):
        inner = u'<WrapPanel x:Name="G_{}"/>'.format(gi)
        if grp.get("cards"):
            inner = (u'<WrapPanel x:Name="GT_{gi}" Margin="0,0,0,6"/><WrapPanel x:Name="GF_{gi}"/><ScrollViewer MaxHeight="252" Margin="0,2,0,6" '
                     u'VerticalScrollBarVisibility="Auto">{sb}<WrapPanel x:Name="GC_{gi}"/>'
                     u'</ScrollViewer>'.format(gi=gi, sb=_DARK_SCROLL)) + inner
        group_parts.append(
            u'<Border x:Name="GB_{gi}" CornerRadius="16" Background="#151F35" Padding="18,14,10,6">'
            u'<StackPanel><TextBlock Foreground="#C8D0E2" FontSize="13" Margin="0,0,0,10" '
            u'TextWrapping="Wrap"><Run Text="{label}"/><Run x:Name="GS_{gi}" Text="" '
            u'Foreground="#A06CFB" FontWeight="SemiBold"/></TextBlock>{inner}</StackPanel></Border>'
            .format(gi=gi, label=_esc(grp["label"]), inner=inner))
    groups_xaml = u""
    if group_parts:
        grid = (u'<Grid Margin="0,0,6,0"><Grid.ColumnDefinitions>{cols}</Grid.ColumnDefinitions>'
                u'<Grid.RowDefinitions>{rows}</Grid.RowDefinitions>{cards}</Grid>').format(
            cols=u'<ColumnDefinition Width="*"/>' * columns,
            rows=u'<RowDefinition Height="Auto"/>' * len(groups), cards=u"".join(group_parts))
        groups_xaml = (u'<ScrollViewer x:Name="GScroll" Margin="0,20,0,0" MaxHeight="{mh}" '
                       u'VerticalScrollBarVisibility="Auto">{sb}{grid}</ScrollViewer>'
                       .format(mh=int(max_height), sb=_DARK_SCROLL, grid=grid))

    # --- number fields card ---
    field_parts = []
    f_cols = columns if len(fields) > 2 else 1
    for i, f in enumerate(fields):
        hint = f.get("hint", u"")
        hint_xaml = (u'<TextBlock Text="{}" Foreground="#6B7896" FontSize="11.5" Margin="0,2,0,0" '
                     u'TextWrapping="Wrap"/>'.format(_esc(hint)) if hint else u"")
        field_parts.append(
            u'<Grid x:Name="FR_{key}"><Grid.ColumnDefinitions><ColumnDefinition Width="*"/>'
            u'<ColumnDefinition Width="{bw}"/></Grid.ColumnDefinitions>'
            u'<StackPanel VerticalAlignment="Center" Margin="0,0,12,0">'
            u'<TextBlock Text="{label}" Foreground="#C8D0E2" FontSize="13"/>{hint}</StackPanel>'
            u'<Border Grid.Column="1" VerticalAlignment="Center" MinHeight="34" CornerRadius="12" '
            u'Background="#0E1525" BorderBrush="#5B47C9" '
            u'BorderThickness="1.3" Padding="12,4"><Grid><Grid.ColumnDefinitions>'
            u'<ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>'
            u'<TextBox x:Name="F_{key}" Background="Transparent" BorderThickness="0" Foreground="White" '
            u'CaretBrush="White" FontSize="15" FontWeight="SemiBold" SelectionBrush="#7457F5" '
            u'VerticalContentAlignment="Center"/>'
            u'<TextBlock Grid.Column="1" Text="{unit}" Foreground="#8B6CFA" FontSize="12.5" '
            u'FontWeight="SemiBold" VerticalAlignment="Center" Margin="6,0,0,0"/></Grid></Border>'
            u'</Grid>'.format(label=_esc(f["label"]), hint=hint_xaml, key=f["key"], bw=110 if f_cols > 1 else 140,
                              unit=_esc(f.get("unit", u""))))
    fields_xaml = u""
    if field_parts:
        fields_xaml = (u'<Border Margin="0,12,0,0" CornerRadius="16" Background="#151F35" '
                       u'Padding="18,14"><UniformGrid Columns="{}">{}</UniformGrid></Border>'
                       .format(f_cols, u"".join(field_parts)))

    note_xaml = (u'<TextBlock Text="{}" Foreground="#6B7896" FontSize="12" TextWrapping="Wrap" '
                 u'Margin="2,12,0,0"/>'.format(_esc(note)) if note else u"")
    buttons_xaml = (
        u'<TextBlock x:Name="ErrorText" Foreground="#F04461" FontSize="12" Margin="2,10,0,0" '
        u'Visibility="Collapsed" TextWrapping="Wrap"/>'
        u'<StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">'
        u'<Button x:Name="CancelBtn" Style="{{StaticResource Ghost}}" Content="Cancel" Margin="0,0,10,0"/>'
        u'<Button x:Name="OkBtn" Style="{{StaticResource Primary}}" Content="{ok}" IsDefault="True"/>'
        u'</StackPanel>'
    ).format(ok=_esc(ok_text))
    body = _rows_xaml(rows) + groups_xaml + fields_xaml + note_xaml + buttons_xaml

    win = _build(title, subtitle, icon, body, width=width)
    err = win.FindName("ErrorText")
    state = {"value": None}

    # Fill each group with RadioButtons (one choice per group)
    from System.Windows.Controls import RadioButton, TextBlock, Grid
    pick_style = win.FindResource("Pick")
    card_style = None

    def _chip(text, group_name):
        rb = RadioButton()
        rb.Style = pick_style
        rb.GroupName = group_name
        label = TextBlock()
        label.Text = u"{}".format(text)
        rb.Content = label
        return rb

    def _fill_cards(gi, grp, items):
        cards = []          # (radio, filter tag, tab)
        panel = win.FindName("GC_{}".format(gi))
        name_run = win.FindName("GS_{}".format(gi))
        def _remove_card(rb, value):
            """x clicked: the group's on_remove asks and removes; then the card leaves."""
            if not grp["on_remove"](value, win):
                return
            was_checked = rb.IsChecked
            panel.Children.Remove(rb)
            for lst in (items, cards):
                lst[:] = [it for it in lst if it[0] is not rb]
            if was_checked:
                for other, _, _ in cards:
                    if other.Visibility == Visibility.Visible:
                        other.IsChecked = True
                        break
                else:
                    if items:
                        items[0][0].IsChecked = True
            _apply()

        for opt in grp["cards"]:
            rb = _gallery_card(opt, card_style, u"grp_{}".format(gi))
            rb.Checked += lambda s, a, text=opt["text"]: setattr(name_run, "Text", u":  " + text)
            panel.Children.Add(rb)
            items.append((rb, opt["value"]))
            cards.append((rb, opt.get("tag"), opt.get("tab")))
            if opt.get("removable") and grp.get("on_remove"):
                rb.Content.FindName("Del").Click += \
                    lambda s, a, rb=rb, v=opt["value"]: _remove_card(rb, v)
        tabs = list(grp.get("tabs") or [])
        start_tab = None
        if tabs:
            start_tab = tabs[0][0]
            for opt in grp["cards"]:
                if opt["value"] == grp.get("value") and opt.get("tab"):
                    start_tab = opt["tab"]
        view = {"tab": start_tab, "flt": None}
        flt_chips = []      # (chip, tag)

        def _apply():
            for rb, t, tab in cards:
                ok = (view["tab"] is None or tab == view["tab"]) and \
                    (view["flt"] is None or t == view["flt"])
                rb.Visibility = Visibility.Visible if ok else Visibility.Collapsed
            # filter chips only for the mounts this tab has
            here = set(t for _, t, tab in cards if view["tab"] is None or tab == view["tab"])
            for chip, tag in flt_chips:
                chip.Visibility = Visibility.Visible if tag is None or tag in here else \
                    Visibility.Collapsed

        def _set_tab(tab):
            view["tab"] = tab
            view["flt"] = None
            for chip, tag in flt_chips:
                if tag is None:
                    chip.IsChecked = True
            _apply()
            # the chosen card went out of sight: choose the first card of this tab
            if any(rb.IsChecked and rb.Visibility != Visibility.Visible for rb, _, _ in cards):
                for rb, _, tb in cards:
                    if tb == tab:
                        rb.IsChecked = True
                        break

        def _set_filter(tag):
            view["flt"] = tag
            _apply()

        if tabs:
            tbar = win.FindName("GT_{}".format(gi))
            for tab, text in tabs:
                chip = _chip(text, u"tab_{}".format(gi))
                chip.FontSize = 14
                chip.FontWeight = FontWeights.SemiBold
                chip.MinWidth = 110
                chip.IsChecked = tab == start_tab
                chip.Checked += lambda s, a, tab=tab: _set_tab(tab)
                tbar.Children.Add(chip)
        if grp.get("filters"):
            bar = win.FindName("GF_{}".format(gi))
            for tag, text in [(None, u"All")] + list(grp["filters"]):
                chip = _chip(text, u"flt_{}".format(gi))
                chip.IsChecked = tag is None
                chip.Checked += lambda s, a, tag=tag: _set_filter(tag)
                bar.Children.Add(chip)
                flt_chips.append((chip, tag))
        _apply()
        return name_run

    radios = []   # per group: list of (radio, value)
    for gi, grp in enumerate(groups):
        panel = win.FindName("G_{}".format(gi))
        items = []
        name_run = None
        if grp.get("cards"):
            if card_style is None:
                card_style = XamlReader.Parse(_CARD_STYLE)
            name_run = _fill_cards(gi, grp, items)
        for value, text in grp.get("options") or []:
            rb = _chip(text, u"grp_{}".format(gi))
            if name_run is not None:
                rb.Checked += lambda s, a, run=name_run: setattr(run, "Text", u"")
            panel.Children.Add(rb)
            items.append((rb, value))
        current = grp.get("value")
        for rb, value in items:
            if current is not None and value == current:
                rb.IsChecked = True
                break
        else:
            if items:
                items[0][0].IsChecked = True
        radios.append(items)

    boxes = {}
    for f in fields:
        box = win.FindName("F_" + f["key"])
        box.Text = u"{}".format(f.get("value", u""))
        boxes[f["key"]] = box

    def _chosen(gi):
        for rb, value in radios[gi]:
            if rb.IsChecked:
                return value
        return None

    by_key = dict((grp["key"], gi) for gi, grp in enumerate(groups))

    def _shown(item):
        rule = item.get("show_for")
        return not rule or _chosen(by_key[rule[0]]) in rule[1]

    def _arrange(sender=None, args=None):
        """Show / hide groups and fields by their rule and close the gaps."""
        row = col = 0
        for gi, grp in enumerate(groups):
            card = win.FindName("GB_{}".format(gi))
            if not _shown(grp):
                card.Visibility = Visibility.Collapsed
                continue
            card.Visibility = Visibility.Visible
            wide = bool(grp.get("cards"))
            if wide and col:
                row, col = row + 1, 0
            Grid.SetRow(card, row)
            Grid.SetColumn(card, col)
            Grid.SetColumnSpan(card, columns if wide else 1)
            card.Margin = Thickness(0 if col == 0 else 6, 12 if row else 0,
                                    0 if wide or col == columns - 1 else 6, 0)
            col = columns if wide else col + 1
            if col >= columns:
                row, col = row + 1, 0
        n = 0
        for f in fields:
            line = win.FindName("FR_" + f["key"])
            if _shown(f):
                line.Visibility = Visibility.Visible
                last_col = n % f_cols == f_cols - 1
                line.Margin = Thickness(0 if n % f_cols == 0 else 12, 0 if n < f_cols else 12,
                                        0 if last_col else 12, 0)
                n += 1
            else:
                line.Visibility = Visibility.Collapsed
        _fit()

    def _fit(sender=None, args=None):
        """Small screens: shrink the scrolling part so the buttons always stay on screen."""
        scroll = win.FindName("GScroll")
        if scroll is None or not win.IsLoaded:
            return
        from System.Windows import SystemParameters
        area = SystemParameters.WorkArea
        scroll.MaxHeight = float(max_height)
        win.UpdateLayout()
        extra = win.ActualHeight - area.Height
        if extra > 0:
            scroll.MaxHeight = max(160.0, scroll.ActualHeight - extra)
            win.UpdateLayout()
            win.Top = area.Top + max(0.0, (area.Height - win.ActualHeight) / 2.0)

    for key in set(x["show_for"][0] for x in groups + fields if x.get("show_for")):
        for rb, _ in radios[by_key[key]]:
            rb.Checked += _arrange
    _arrange()
    win.Loaded += _fit

    def _ok(sender, args):
        values = {}
        for gi, grp in enumerate(groups):
            values[grp["key"]] = _chosen(gi)
        for f in fields:
            text = (boxes[f["key"]].Text or u"").strip().replace(u",", u".")
            if not _shown(f):
                try:
                    values[f["key"]] = float(text)
                except Exception:
                    values[f["key"]] = float(f.get("value") or 0)
                continue
            try:
                values[f["key"]] = float(text)
            except Exception:
                err.Text = u"{} must be a number.".format(f["label"])
                err.Visibility = Visibility.Visible
                boxes[f["key"]].Focus()
                boxes[f["key"]].SelectAll()
                return
        state["value"] = values
        win.Close()

    win.FindName("OkBtn").Click += _ok
    win.FindName("CancelBtn").Click += lambda s, a: win.Close()
    win.ShowDialog()
    return state["value"]


# =================================================================
# Public: result dialog
# =================================================================
def show_result(title, status=u"success", headline=u"", stats=None, details=None,
                button_text=u"Got it"):
    """Show a result card.

    status : 'success' (green check), 'warning' (amber), 'error' (red)
    stats  : list of (value, label) tiles, e.g. [("19", "Elements moved")]
    details: list of extra note lines
    """
    st = STATUS.get(status, STATUS["success"])
    sub = headline or st["label"]
    button_xaml = (
        u'<StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">'
        u'<Button x:Name="OkBtn" Style="{{StaticResource Primary}}" Content="{b}" IsDefault="True"/>'
        u'</StackPanel>'
    ).format(b=_esc(button_text))
    body = _stats_xaml(stats, st["color"]) + _details_xaml(details) + button_xaml

    win = _build(title, sub, status if status in STATUS else u"success", body,
                 subcolor=st["color"])
    win.FindName("OkBtn").Click += lambda s, a: win.Close()
    win.ShowDialog()


# =================================================================
# Public: yes / no confirmation card
# =================================================================
def confirm(title, headline=u"", details=None, ok_text=u"OK", status=u"warning", owner=None):
    """Card with Cancel + OK. Returns True if OK was clicked."""
    st = STATUS.get(status, STATUS["warning"])
    buttons = (
        u'<StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">'
        u'<Button x:Name="CancelBtn" Style="{{StaticResource Ghost}}" Content="Cancel" Margin="0,0,10,0" IsCancel="True"/>'
        u'<Button x:Name="OkBtn" Style="{{StaticResource Primary}}" Content="{ok}"/>'
        u'</StackPanel>').format(ok=_esc(ok_text))
    win = _build(title, headline, status if status in STATUS else u"warning",
                 _details_xaml(details) + buttons, subcolor=st["color"])
    if owner is not None:
        try:
            win.Owner = owner
        except Exception:
            pass
    state = {"ok": False}

    def _ok(s, a):
        state["ok"] = True
        win.Close()
    win.FindName("OkBtn").Click += _ok
    win.FindName("CancelBtn").Click += lambda s, a: win.Close()
    win.ShowDialog()
    return state["ok"]


# =================================================================
# Public: card with a few buttons (returns the key of the one clicked)
# =================================================================
def ask_buttons(title, headline=u"", details=None, buttons=None, icon=u"hanger", closed=None,
                width=440):
    """buttons: [(key, text), ...] left to right; the last one is the main (Enter) button.
    Closing the card (X) returns `closed`."""
    buttons = buttons or [(u"ok", u"OK")]
    parts = []
    for i, (key, text) in enumerate(buttons):
        last = i == len(buttons) - 1
        parts.append(u'<Button x:Name="Btn{i}" Style="{{StaticResource {s}}}" Content="{t}"{m}{d}/>'.format(
            i=i, s=u"Primary" if last else u"Ghost", t=_esc(text),
            m=u"" if last else u' Margin="0,0,10,0"', d=u' IsDefault="True"' if last else u""))
    body = (_details_xaml(details) +
            u'<StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">' +
            u"".join(parts) + u'</StackPanel>')
    win = _build(title, headline, icon if icon in STATUS else u"hanger", body, width=width)
    state = {"key": closed}

    def _make(key):
        def _click(s, a):
            state["key"] = key
            win.Close()
        return _click
    for i, (key, _text) in enumerate(buttons):
        win.FindName("Btn%d" % i).Click += _make(key)
    win.ShowDialog()
    return state["key"]


# =================================================================
# Public: short message (replaces forms.alert / TaskDialog.Show)
# =================================================================
def alert(title, message, status=u"warning", headline=None):
    """One-line message card. status: 'success', 'warning' or 'error'."""
    default_head = {u"success": u"Done", u"warning": u"Heads up", u"error": u"Something went wrong"}
    show_result(title, status, headline or default_head.get(status, u""),
                details=[message] if message else None)


# =================================================================
# Public: multi-field form (text fields + toggle switches)
# =================================================================
def ask_form(title, subtitle=u"", fields=None, toggles=None, rows=None, note=u"",
             icon=u"settings", ok_text=u"OK", validate=None, width=400):
    """Dark form with several inputs. Returns a dict, or None if cancelled.

    fields : list of dicts {key, label, value, unit (opt), hint (opt), enabled (opt, default True)}
    toggles: list of dicts {key, label, value}
    rows   : optional info card, list of (label, value)
    validate(values) -> error string (dialog stays open and shows it)
                        or a dict / any non-string value (returned to the caller)
    Without validate, the raw dict {key: text or bool} is returned.
    """
    fields = fields or []
    toggles = toggles or []

    # --- text fields card ---
    field_parts = []
    for i, f in enumerate(fields):
        enabled = f.get("enabled", True)
        top = u"0" if i == 0 else u"12"
        hint = f.get("hint", u"")
        hint_xaml = (u'<TextBlock Text="{}" Foreground="#6B7896" FontSize="11.5" Margin="0,2,0,0" '
                     u'TextWrapping="Wrap"/>'.format(_esc(hint)) if hint else u"")
        field_parts.append(
            u'<Grid Margin="0,{top},0,0" Opacity="{op}">'
            u'<Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="150"/>'
            u'</Grid.ColumnDefinitions>'
            u'<StackPanel VerticalAlignment="Center" Margin="0,0,12,0">'
            u'<TextBlock Text="{label}" Foreground="#C8D0E2" FontSize="13"/>{hint}</StackPanel>'
            u'<Border Grid.Column="1" CornerRadius="12" Background="#0E1525" BorderBrush="{bb}" '
            u'BorderThickness="1.3" Padding="12,4">'
            u'<Grid><Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/>'
            u'</Grid.ColumnDefinitions>'
            u'<TextBox x:Name="F_{key}" IsEnabled="{en}" Background="Transparent" BorderThickness="0" '
            u'Foreground="White" CaretBrush="White" FontSize="15" FontWeight="SemiBold" '
            u'SelectionBrush="#7457F5" VerticalContentAlignment="Center"/>'
            u'<TextBlock Grid.Column="1" Text="{unit}" Foreground="#8B6CFA" FontSize="12.5" '
            u'FontWeight="SemiBold" VerticalAlignment="Center" Margin="6,0,0,0"/></Grid></Border>'
            u'</Grid>'.format(
                top=top, op=(u"1" if enabled else u"0.4"), label=_esc(f["label"]), hint=hint_xaml,
                bb=(u"#5B47C9" if enabled else u"#26324D"), key=f["key"],
                en=(u"True" if enabled else u"False"), unit=_esc(f.get("unit", u""))))
    fields_xaml = u""
    if field_parts:
        fields_xaml = (u'<Border Margin="0,20,0,0" CornerRadius="16" Background="#151F35" '
                       u'Padding="18,16"><StackPanel>{}</StackPanel></Border>'.format(u"".join(field_parts)))

    # --- toggle switches card ---
    toggle_parts = []
    for i, t in enumerate(toggles):
        top = u"0" if i == 0 else u"12"
        toggle_parts.append(
            u'<CheckBox x:Name="T_{key}" Style="{{StaticResource Toggle}}" Margin="0,{top},0,0">'
            u'<TextBlock Text="{label}" TextWrapping="Wrap" Foreground="#C8D0E2"/></CheckBox>'
            .format(key=t["key"], top=top, label=_esc(t["label"])))
    toggles_xaml = u""
    if toggle_parts:
        toggles_xaml = (u'<Border Margin="0,12,0,0" CornerRadius="16" Background="#151F35" '
                        u'Padding="18,14"><StackPanel>{}</StackPanel></Border>'.format(u"".join(toggle_parts)))

    note_xaml = (u'<TextBlock Text="{}" Foreground="#6B7896" FontSize="12" TextWrapping="Wrap" '
                 u'Margin="2,12,0,0"/>'.format(_esc(note)) if note else u"")

    buttons_xaml = (
        u'<TextBlock x:Name="ErrorText" Foreground="#F04461" FontSize="12" Margin="2,10,0,0" '
        u'Visibility="Collapsed" TextWrapping="Wrap"/>'
        u'<StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">'
        u'<Button x:Name="CancelBtn" Style="{{StaticResource Ghost}}" Content="Cancel" Margin="0,0,10,0"/>'
        u'<Button x:Name="OkBtn" Style="{{StaticResource Primary}}" Content="{ok}" IsDefault="True"/>'
        u'</StackPanel>'
    ).format(ok=_esc(ok_text))
    body = _rows_xaml(rows) + fields_xaml + toggles_xaml + note_xaml + buttons_xaml

    win = _build(title, subtitle, icon, body, width=width)
    err = win.FindName("ErrorText")
    state = {"value": None}

    boxes = {}
    for f in fields:
        box = win.FindName("F_" + f["key"])
        box.Text = u"{}".format(f.get("value", u""))
        boxes[f["key"]] = box
    checks = {}
    for t in toggles:
        cb = win.FindName("T_" + t["key"])
        cb.IsChecked = bool(t.get("value"))
        checks[t["key"]] = cb

    def _collect():
        values = {}
        for k, box in boxes.items():
            values[k] = (box.Text or u"").strip()
        for k, cb in checks.items():
            values[k] = bool(cb.IsChecked)
        return values

    def _ok(sender, args):
        values = _collect()
        outcome = validate(values) if validate else values
        if isinstance(outcome, basestring):
            err.Text = outcome
            err.Visibility = Visibility.Visible
            return
        state["value"] = outcome
        win.Close()

    win.FindName("OkBtn").Click += _ok
    win.FindName("CancelBtn").Click += lambda s, a: win.Close()

    def _loaded(sender, args):
        for f in fields:
            if f.get("enabled", True):
                boxes[f["key"]].Focus()
                boxes[f["key"]].SelectAll()
                break
    win.Loaded += _loaded

    win.ShowDialog()
    return state["value"]
