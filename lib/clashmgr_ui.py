# -*- coding: utf-8 -*-
"""Clash Manager window (IronTools dark style).

  ClashWindow(doc, uidoc).show()     modeless: you can keep working in Revit while it is open.

Tabs
  Setup & Run : clash tests, Left / Right trees (model > category > family type), Exclude systems,
                options (type, tolerance, clearance, scope, precision, max time, exact depth),
                Run / Estimate / Save setup / Load setup
  Results     : New / Active / Reviewed / Approved / Resolved, Progress (status), Open in 3D,
                Select A / B, Clear highlights, Refresh, Export, Clear, Group by, Reverse L/R, Show
  3D view     : how the clash view looks (saved until you change it)

Everything that touches Revit runs through an ExternalEvent (Revit only allows the API there).
"""

import os
import json
import traceback

import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
clr.AddReference("System.Xaml")

import System
from System import Action
from System.Windows import Visibility, Thickness, GridLength, HorizontalAlignment, VerticalAlignment, \
    TextWrapping, FontWeights
from System.Windows.Markup import XamlReader
from System.Windows.Controls import (Grid, TextBlock, CheckBox, Button, ListBoxItem, StackPanel, Orientation,
                                     Border, ComboBoxItem, RadioButton, WrapPanel)
from System.Windows.Controls.Primitives import PlacementMode
from System.Windows.Threading import Dispatcher, DispatcherPriority
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEvent

import irontools_ui as ui
import templatemgr_ui as tmu
import clashmgr as cm

_brush = tmu._brush
WHITE, TEXT, MUTED, DIM = tmu.WHITE, tmu.TEXT, tmu.MUTED, tmu.DIM
PURPLE, ORANGE = tmu.PURPLE, tmu.ORANGE
ST_COL = {u"New": u"#F04461", u"Active": u"#F5A524", u"Reviewed": u"#3B82F6", u"Approved": u"#8B6CFA",
          u"Resolved": u"#22C55E"}
COLORS = [(u"#22C55E", u"Green"), (u"#F04461", u"Red"), (u"#3B82F6", u"Blue"), (u"#F5A524", u"Orange"),
          (u"#FACC15", u"Yellow"), (u"#8B6CFA", u"Purple"), (u"#06B6D4", u"Cyan"), (u"#EC4899", u"Pink")]

ui.STATUS.setdefault("clash", {"color": "#8B6CFA", "soft": "#268B6CFA",
                               "path": "M12,21 L28,21 L28,37 L12,37 Z M22,14 L39,14 L39,31 L22,31 Z",
                               "label": ""})

GROUPS = [u"None", u"Domains", u"Categories", u"Level → Category", u"Level → Domain", u"Status",
          u"Grid location"]
SHOWS = [u"All", u"Unresolved", u"New", u"Active", u"Reviewed", u"Approved", u"Resolved"]
SCOPES = [u"Whole model", u"Visible in view", u"Current selection"]
PRECISIONS = [u"Coarse (fast)", u"Normal", u"Fine (slow)"]
TYPES = [u"Hard", u"Clearance", u"Duplicates"]


# =================================================================
# ExternalEvent bridge
# =================================================================
class _Handler(IExternalEventHandler):
    def __init__(self):
        self.jobs = []
        self.on_error = None

    def Execute(self, uiapp):
        jobs, self.jobs = self.jobs, []
        for fn in jobs:
            try:
                fn(uiapp)
            except Exception as ex:
                if self.on_error is not None:
                    self.on_error(ex, traceback.format_exc())

    def GetName(self):
        return "IronTools Clash Manager"


class Bridge(object):
    def __init__(self):
        self.handler = _Handler()
        self.event = ExternalEvent.Create(self.handler)

    def run(self, fn):
        self.handler.jobs.append(fn)
        self.event.Raise()


def pump():
    """Let the window repaint / take clicks while Revit is busy in our job."""
    try:
        Dispatcher.CurrentDispatcher.Invoke(DispatcherPriority.Background, Action(lambda: None))
    except Exception:
        pass


# =================================================================
# XAML
# =================================================================
_STYLES = u"""
    <Style x:Key="Tab" TargetType="RadioButton">
      <Setter Property="Foreground" Value="#7F8BA7"/>
      <Setter Property="FontSize" Value="14.5"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Margin" Value="0,0,28,0"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="RadioButton">
            <StackPanel Background="Transparent">
              <ContentPresenter Margin="2,0,2,7"/>
              <Border x:Name="ln" Height="3" CornerRadius="1.5" Background="Transparent"/>
            </StackPanel>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter Property="Foreground" Value="#E6EAF4"/></Trigger>
              <Trigger Property="IsChecked" Value="True">
                <Setter Property="Foreground" Value="White"/>
                <Setter TargetName="ln" Property="Background" Value="#8B6CFA"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Plain" TargetType="Button">
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Foreground" Value="#9AA6C1"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border Background="Transparent"><ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/></Border>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Menu" TargetType="Button">
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Foreground" Value="#E6EAF4"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="HorizontalContentAlignment" Value="Left"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" CornerRadius="8" Padding="12,8" Background="Transparent">
              <ContentPresenter HorizontalAlignment="Left"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="Background" Value="#2C2456"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Field" TargetType="TextBox">
      <Setter Property="Foreground" Value="White"/>
      <Setter Property="CaretBrush" Value="White"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="SelectionBrush" Value="#7457F5"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="TextBox">
            <Border x:Name="bd" CornerRadius="10" Background="#0E1525" BorderBrush="#26324D" BorderThickness="1.3"
                    Padding="10,6" MinHeight="34">
              <ScrollViewer x:Name="PART_ContentHost" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsKeyboardFocused" Value="True"><Setter TargetName="bd" Property="BorderBrush" Value="#7457F5"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Combo" TargetType="ComboBox">
      <Setter Property="Foreground" Value="White"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="Height" Value="34"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="ComboBox">
            <Grid>
              <ToggleButton Focusable="False" ClickMode="Press"
                  IsChecked="{Binding IsDropDownOpen, Mode=TwoWay, RelativeSource={RelativeSource TemplatedParent}}">
                <ToggleButton.Template>
                  <ControlTemplate TargetType="ToggleButton">
                    <Border x:Name="bd" CornerRadius="10" Background="#0E1525" BorderBrush="#26324D" BorderThickness="1.3">
                      <Path HorizontalAlignment="Right" VerticalAlignment="Center" Margin="0,0,12,0"
                            Data="M0,0 L4.5,4.5 L9,0" Stroke="#9AA6C1" StrokeThickness="1.6"/>
                    </Border>
                    <ControlTemplate.Triggers>
                      <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="BorderBrush" Value="#7457F5"/></Trigger>
                    </ControlTemplate.Triggers>
                  </ControlTemplate>
                </ToggleButton.Template>
              </ToggleButton>
              <ContentPresenter IsHitTestVisible="False" Margin="12,0,30,0" VerticalAlignment="Center"
                  Content="{TemplateBinding SelectionBoxItem}"/>
              <Popup IsOpen="{TemplateBinding IsDropDownOpen}" Placement="Bottom" AllowsTransparency="True"
                     Focusable="False" PopupAnimation="Fade">
                <Border Background="#151F35" BorderBrush="#2E3B5C" BorderThickness="1" CornerRadius="10" Padding="4"
                        Margin="0,4,0,0" MinWidth="{TemplateBinding ActualWidth}" MaxHeight="340">
                  <ScrollViewer VerticalScrollBarVisibility="Auto"><ItemsPresenter/></ScrollViewer>
                </Border>
              </Popup>
            </Grid>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="ComboBoxItem">
      <Setter Property="Foreground" Value="#E6EAF4"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="ComboBoxItem">
            <Border x:Name="bd" CornerRadius="7" Padding="10,6" Background="Transparent"><ContentPresenter/></Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsHighlighted" Value="True"><Setter TargetName="bd" Property="Background" Value="#2C2456"/></Trigger>
              <Trigger Property="IsSelected" Value="True"><Setter Property="Foreground" Value="#C9B8FF"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Card" TargetType="Border">
      <Setter Property="CornerRadius" Value="18"/>
      <Setter Property="Background" Value="#151F35"/>
      <Setter Property="Padding" Value="16,12"/>
    </Style>
    <Style x:Key="Label" TargetType="TextBlock">
      <Setter Property="Foreground" Value="#9AA6C1"/>
      <Setter Property="FontSize" Value="12"/>
      <Setter Property="Margin" Value="2,0,0,5"/>
    </Style>
"""

_MAIN = u"""
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        ResizeMode="CanResizeWithGrip" Width="1240" Height="860" MinWidth="980" MinHeight="620"
        WindowStartupLocation="CenterScreen" ShowInTaskbar="True" FontFamily="Segoe UI"
        Title="Clash Manager">
  <Window.Resources>__RES__</Window.Resources>
  <Border x:Name="Root" Margin="14" CornerRadius="22" Background="#0E1525" BorderBrush="#1F2A44" BorderThickness="1">
    <Border.Effect><DropShadowEffect BlurRadius="26" ShadowDepth="0" Opacity="0.55" Color="#000000"/></Border.Effect>
    <Grid Margin="26,18,26,16">
      <Grid.RowDefinitions>
        <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/>
      </Grid.RowDefinitions>

      <!-- header -->
      <Grid x:Name="Header" Background="Transparent">
        <Grid.ColumnDefinitions>
          <ColumnDefinition Width="Auto"/><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/><ColumnDefinition Width="Auto"/>
        </Grid.ColumnDefinitions>
        <Border Width="48" Height="48" CornerRadius="15" Background="#268B6CFA">
          <Canvas Width="52" Height="52" Margin="-2,-2,0,0">
            <Path Data="__ICON__" Stroke="#8B6CFA" StrokeThickness="3.2" StrokeLineJoin="Round"
                  StrokeStartLineCap="Round" StrokeEndLineCap="Round"/>
          </Canvas>
        </Border>
        <StackPanel Grid.Column="1" Margin="16,0,0,0" VerticalAlignment="Center">
          <TextBlock Text="Clash Manager" Foreground="White" FontSize="20" FontWeight="SemiBold"/>
          <TextBlock x:Name="DocName" Foreground="#7F8BA7" FontSize="12.5" Margin="0,3,0,0"/>
        </StackPanel>
        <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center" Margin="0,0,14,0">
          <TextBlock Text="Clash test" Foreground="#9AA6C1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,10,0"/>
          <ComboBox x:Name="TestCombo" Style="{StaticResource Combo}" Width="230" Margin="0,0,10,0"/>
          <Button x:Name="NewTestBtn" Style="{StaticResource Chip}" Content="+ New" ToolTip="New clash test"/>
          <Button x:Name="RenTestBtn" Style="{StaticResource Chip}" Content="Rename"/>
          <Button x:Name="DupTestBtn" Style="{StaticResource Chip}" Content="Duplicate"/>
          <Button x:Name="DelTestBtn" Style="{StaticResource Chip}" Content="Delete" Margin="0"/>
        </StackPanel>
        <Button x:Name="CloseBtn" Grid.Column="3" Style="{StaticResource Close}" VerticalAlignment="Top"/>
      </Grid>

      <!-- tabs -->
      <StackPanel Grid.Row="1" Orientation="Horizontal" Margin="4,18,0,12">
        <RadioButton x:Name="TabSetup" Style="{StaticResource Tab}" Content="Setup &amp; Run" GroupName="tabs" IsChecked="True"/>
        <RadioButton x:Name="TabResults" Style="{StaticResource Tab}" Content="Results" GroupName="tabs"/>
        <RadioButton x:Name="TabView" Style="{StaticResource Tab}" Content="3D view settings" GroupName="tabs"/>
      </StackPanel>

      <!-- ============ SETUP ============ -->
      <Grid x:Name="SetupPanel" Grid.Row="2">
        <Grid.RowDefinitions><RowDefinition Height="*"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
        <Grid>
          <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="14"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
          __SIDE_LEFT__
          __SIDE_RIGHT__
        </Grid>
        <Border Grid.Row="1" Style="{StaticResource Card}" Margin="0,14,0,0">
          <StackPanel>
            <TextBlock Text="Options" Foreground="White" FontSize="14" FontWeight="SemiBold" Margin="2,0,0,10"/>
            <Grid>
              <Grid.ColumnDefinitions>
                <ColumnDefinition Width="140"/><ColumnDefinition Width="12"/><ColumnDefinition Width="120"/><ColumnDefinition Width="12"/>
                <ColumnDefinition Width="120"/><ColumnDefinition Width="12"/><ColumnDefinition Width="170"/><ColumnDefinition Width="12"/>
                <ColumnDefinition Width="150"/><ColumnDefinition Width="12"/><ColumnDefinition Width="150"/>
              </Grid.ColumnDefinitions>
              <StackPanel><TextBlock Text="Clash type" Style="{StaticResource Label}"/>
                <ComboBox x:Name="TypeCombo" Style="{StaticResource Combo}"/></StackPanel>
              <StackPanel Grid.Column="2"><TextBlock Text="Tolerance (mm)" Style="{StaticResource Label}"
                  ToolTip="Hard clashes that cut in less than this are ignored"/>
                <TextBox x:Name="TolBox" Style="{StaticResource Field}"/></StackPanel>
              <StackPanel Grid.Column="4"><TextBlock x:Name="ClearLabel" Text="Clearance (mm)" Style="{StaticResource Label}"
                  ToolTip="Clearance test: elements closer than this are a clash"/>
                <TextBox x:Name="ClearBox" Style="{StaticResource Field}"/></StackPanel>
              <StackPanel Grid.Column="6"><TextBlock Text="Scope" Style="{StaticResource Label}"/>
                <ComboBox x:Name="ScopeCombo" Style="{StaticResource Combo}"/></StackPanel>
              <StackPanel Grid.Column="8"><TextBlock Text="Clash precision" Style="{StaticResource Label}"/>
                <ComboBox x:Name="PrecCombo" Style="{StaticResource Combo}"/></StackPanel>
              <StackPanel Grid.Column="10"><TextBlock Text="Max run time (min, 0=&#x221E;)" Style="{StaticResource Label}"/>
                <TextBox x:Name="MaxBox" Style="{StaticResource Field}"/></StackPanel>
            </Grid>
            <CheckBox x:Name="ExactChk" Style="{StaticResource Toggle}" Margin="2,12,0,0" HorizontalAlignment="Left">
              <TextBlock Text="Exact penetration depth (slower)" Foreground="#C8D0E2"/>
            </CheckBox>
          </StackPanel>
        </Border>
        <Grid Grid.Row="2" Margin="0,14,0,0">
          <Grid.ColumnDefinitions><ColumnDefinition Width="Auto"/><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
          <StackPanel Orientation="Horizontal">
            <Button x:Name="RunBtn" Style="{StaticResource Primary}" Content="Run" Margin="0,0,10,0"/>
            <Button x:Name="RunAllBtn" Style="{StaticResource Ghost}" Content="Run all tests" Margin="0,0,10,0"/>
            <Button x:Name="EstBtn" Style="{StaticResource Ghost}" Content="Estimate"/>
          </StackPanel>
          <StackPanel Grid.Column="2" Orientation="Horizontal">
            <Button x:Name="SaveSetupBtn" Style="{StaticResource Ghost}" Content="Save setup..." Margin="0,0,10,0"/>
            <Button x:Name="LoadSetupBtn" Style="{StaticResource Ghost}" Content="Load setup..."/>
          </StackPanel>
        </Grid>
      </Grid>

      <!-- ============ RESULTS ============ -->
      <Grid x:Name="ResultsPanel" Grid.Row="2" Visibility="Collapsed">
        <Grid.RowDefinitions>
          <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
          <RowDefinition Height="*"/><RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>
        <Grid>
          <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
          <WrapPanel x:Name="StatPanel"/>
          <TextBlock x:Name="RunInfo" Grid.Column="1" Foreground="#7F8BA7" FontSize="12.5" VerticalAlignment="Center"/>
        </Grid>
        <WrapPanel Grid.Row="1" Margin="0,12,0,0">
          <TextBlock Text="Progress" Foreground="#9AA6C1" FontSize="12.5" VerticalAlignment="Center" Margin="2,0,8,0"/>
          <ComboBox x:Name="ProgCombo" Style="{StaticResource Combo}" Width="130" Margin="0,0,14,0"
                    ToolTip="Set the status of the selected clashes"/>
          <Button x:Name="Open3DBtn" Style="{StaticResource Chip}" Content="Open in 3D"/>
          <Button x:Name="SelABtn" Style="{StaticResource Chip}" Content="Select A"/>
          <Button x:Name="SelBBtn" Style="{StaticResource Chip}" Content="Select B"/>
          <Button x:Name="SelABBtn" Style="{StaticResource Chip}" Content="Select A + B"/>
          <Button x:Name="ClearHlBtn" Style="{StaticResource Chip}" Content="Clear highlights"/>
          <Button x:Name="RefreshBtn" Style="{StaticResource Chip}" Content="Refresh" ToolTip="Run this test again and update the statuses"/>
          <Button x:Name="ExportBtn" Style="{StaticResource Chip}" Content="Export &#x25BE;"/>
          <Button x:Name="ClearBtn" Style="{StaticResource Chip}" Content="Clear" ToolTip="Delete all results of this test"/>
        </WrapPanel>
        <Border Grid.Row="2" Style="{StaticResource Card}" Margin="0,12,0,10" Padding="14,10">
          <Grid>
            <Grid.ColumnDefinitions>
              <ColumnDefinition Width="Auto"/><ColumnDefinition Width="Auto"/><ColumnDefinition Width="Auto"/>
              <ColumnDefinition Width="Auto"/><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/>
            </Grid.ColumnDefinitions>
            <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
              <TextBlock Text="Group by" Foreground="#9AA6C1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,8,0"/>
              <ComboBox x:Name="GroupCombo" Style="{StaticResource Combo}" Width="170"/>
            </StackPanel>
            <StackPanel Grid.Column="1" Orientation="Horizontal" VerticalAlignment="Center" Margin="18,0,0,0">
              <CheckBox x:Name="RevChk" Style="{StaticResource Check}" VerticalAlignment="Center"/>
              <TextBlock Text="Reverse L/R" Foreground="#C8D0E2" FontSize="12.5" Margin="8,0,0,0" VerticalAlignment="Center"/>
            </StackPanel>
            <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center" Margin="18,0,0,0">
              <TextBlock Text="Show" Foreground="#9AA6C1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,8,0"/>
              <ComboBox x:Name="ShowCombo" Style="{StaticResource Combo}" Width="130"/>
            </StackPanel>
            <Grid Grid.Column="4" Margin="18,0,12,0">
              __SEARCH__
            </Grid>
            <StackPanel Grid.Column="5" Orientation="Horizontal" VerticalAlignment="Center">
              <Button x:Name="ExpAllBtn" Style="{StaticResource Chip}" Content="Expand all"/>
              <Button x:Name="ColAllBtn" Style="{StaticResource Chip}" Content="Collapse all" Margin="0"/>
            </StackPanel>
          </Grid>
        </Border>
        <Border Grid.Row="3" Style="{StaticResource Card}" Padding="10,10,6,8">
          <Grid>
            <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/></Grid.RowDefinitions>
            <Grid x:Name="HeadRow" Margin="12,0,22,6"/>
            <ListBox x:Name="ClashList" Grid.Row="1" SelectionMode="Extended" Background="Transparent" BorderThickness="0"
                     ItemContainerStyle="{StaticResource Row}" ScrollViewer.HorizontalScrollBarVisibility="Disabled"
                     VirtualizingStackPanel.IsVirtualizing="True"/>
            <TextBlock x:Name="EmptyHint" Grid.Row="1" Foreground="#55607A" FontSize="14" HorizontalAlignment="Center"
                       VerticalAlignment="Center" TextAlignment="Center"
                       Text="No run yet &#x2014; pick categories for each side and press Run."/>
          </Grid>
        </Border>
        <Border Grid.Row="4" Style="{StaticResource Card}" Margin="0,10,0,0" Padding="16,12">
          <Grid>
            <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="16"/><ColumnDefinition Width="200"/>
              <ColumnDefinition Width="10"/><ColumnDefinition Width="2*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
            <StackPanel VerticalAlignment="Center">
              <TextBlock x:Name="DetTitle" Foreground="White" FontSize="14" FontWeight="SemiBold" Text="Select a clash"/>
              <TextBlock x:Name="DetA" Foreground="#4ADE80" FontSize="12" Margin="0,4,0,0" TextTrimming="CharacterEllipsis"/>
              <TextBlock x:Name="DetB" Foreground="#F87171" FontSize="12" Margin="0,2,0,0" TextTrimming="CharacterEllipsis"/>
              <TextBlock x:Name="DetInfo" Foreground="#7F8BA7" FontSize="11.5" Margin="0,2,0,0" TextTrimming="CharacterEllipsis"/>
            </StackPanel>
            <StackPanel Grid.Column="2"><TextBlock Text="Assigned to" Style="{StaticResource Label}"/>
              <TextBox x:Name="AssignBox" Style="{StaticResource Field}"/></StackPanel>
            <StackPanel Grid.Column="4"><TextBlock Text="Comment" Style="{StaticResource Label}"/>
              <TextBox x:Name="CommentBox" Style="{StaticResource Field}"/></StackPanel>
            <Button x:Name="SaveNoteBtn" Grid.Column="5" Style="{StaticResource Chip}" Content="Save note"
                    VerticalAlignment="Bottom" Margin="12,0,0,4"/>
          </Grid>
        </Border>
      </Grid>

      <!-- ============ 3D VIEW SETTINGS ============ -->
      <ScrollViewer x:Name="ViewPanel" Grid.Row="2" Visibility="Collapsed" VerticalScrollBarVisibility="Auto">
        <StackPanel Margin="0,0,10,0">
          <Border Style="{StaticResource Card}" Padding="20,16">
            <StackPanel x:Name="ViewRows"/>
          </Border>
          <StackPanel Orientation="Horizontal" Margin="0,14,0,0">
            <Button x:Name="VsSaveBtn" Style="{StaticResource Primary}" Content="Save as default" Margin="0,0,10,0"/>
            <Button x:Name="VsApplyBtn" Style="{StaticResource Ghost}" Content="Apply to the view now" Margin="0,0,10,0"/>
            <Button x:Name="VsResetBtn" Style="{StaticResource Ghost}" Content="Reset"/>
          </StackPanel>
        </StackPanel>
      </ScrollViewer>

      <!-- footer -->
      <Grid Grid.Row="3" Margin="0,14,0,0">
        <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="220"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
        <TextBlock x:Name="Status" Foreground="#7F8BA7" FontSize="12.5" TextWrapping="Wrap" VerticalAlignment="Center"/>
        <Border x:Name="BarTrack" Grid.Column="1" Height="6" CornerRadius="3" Background="#1A2540" Visibility="Hidden"
                VerticalAlignment="Center" Margin="12,0">
          <Border x:Name="BarFill" CornerRadius="3" Background="#8B6CFA" HorizontalAlignment="Left" Width="0"/>
        </Border>
        <Button x:Name="CancelBtn" Grid.Column="2" Style="{StaticResource Chip}" Content="Stop" Visibility="Collapsed" Margin="0"/>
      </Grid>

      <!-- popups -->
      <Popup x:Name="ExportPop" StaysOpen="False" AllowsTransparency="True" Placement="Bottom">
        <Border Background="#151F35" BorderBrush="#2E3B5C" BorderThickness="1" CornerRadius="12" Padding="6" Margin="0,4,0,0">
          <StackPanel>
            <Button x:Name="ExXlsImg" Style="{StaticResource Menu}" Content="Excel report with images..."/>
            <Button x:Name="ExXls" Style="{StaticResource Menu}" Content="Excel report (no images)..."/>
            <Button x:Name="ExHtml" Style="{StaticResource Menu}" Content="Interference report (HTML) with images..."/>
            <Button x:Name="ExXml" Style="{StaticResource Menu}" Content="Navisworks XML..."/>
          </StackPanel>
        </Border>
      </Popup>
      <Popup x:Name="ExcludePop" StaysOpen="False" AllowsTransparency="True" Placement="Bottom">
        <Border Background="#151F35" BorderBrush="#2E3B5C" BorderThickness="1" CornerRadius="12" Padding="12,10" Margin="0,4,0,0"
                MaxHeight="380" MinWidth="240">
          <StackPanel>
            <TextBlock Text="Exclude systems" Foreground="White" FontWeight="SemiBold" FontSize="13" Margin="0,0,0,8"/>
            <ScrollViewer VerticalScrollBarVisibility="Auto" MaxHeight="320"><StackPanel x:Name="ExcludeList"/></ScrollViewer>
          </StackPanel>
        </Border>
      </Popup>
    </Grid>
  </Border>
</Window>
"""

_SIDE = u"""
<Border Grid.Column="__COL__" Style="{StaticResource Card}" Padding="14,12,8,10">
  <Grid>
    <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/></Grid.RowDefinitions>
    <Grid Margin="2,0,6,10">
      <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
      <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
        <TextBlock Text="__TITLE__" Foreground="White" FontSize="15" FontWeight="SemiBold"/>
        <TextBlock Text="__SUB__" Foreground="__SUBCOL__" FontSize="12" Margin="8,2,0,0" VerticalAlignment="Center"/>
      </StackPanel>
      <StackPanel Grid.Column="1" Orientation="Horizontal">
        <Button x:Name="__P__All" Style="{StaticResource Chip}" Content="Select all"/>
        <Button x:Name="__P__None" Style="{StaticResource Chip}" Content="Deselect all"/>
        <Button x:Name="__P__Exp" Style="{StaticResource Chip}" Content="Expand all"/>
        <Button x:Name="__P__Col" Style="{StaticResource Chip}" Content="Collapse all" Margin="0"/>
      </StackPanel>
    </Grid>
    <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto">
      <StackPanel x:Name="__P__Tree" Margin="0,0,8,0"/>
    </ScrollViewer>
  </Grid>
</Border>"""


def _side_xaml(col, prefix, title, sub, subcol):
    return (_SIDE.replace(u"__COL__", str(col)).replace(u"__P__", prefix).replace(u"__TITLE__", title)
            .replace(u"__SUB__", sub).replace(u"__SUBCOL__", subcol))


def _tb(text, brush=TEXT, size=13.0, bold=False, margin=None, col=None, trim=True):
    t = TextBlock()
    t.Text = text
    if brush is not None:
        t.Foreground = brush
    t.FontSize = size
    t.VerticalAlignment = VerticalAlignment.Center
    if trim:
        t.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis
    if bold:
        t.FontWeight = FontWeights.SemiBold
    if margin is not None:
        t.Margin = margin
    if col is not None:
        Grid.SetColumn(t, col)
    return t


def _fill_combo(combo, values, selected=None):
    combo.Items.Clear()
    for v in values:
        it = ComboBoxItem()
        it.Content = v
        it.Tag = v
        combo.Items.Add(it)
    _set_combo(combo, selected if selected is not None else (values[0] if values else None))


def _set_combo(combo, value):
    for it in combo.Items:
        if it.Tag == value:
            combo.SelectedItem = it
            return
    if combo.Items.Count:
        combo.SelectedIndex = 0


def _combo_val(combo):
    it = combo.SelectedItem
    return it.Tag if it is not None else None


def _num(text, default=0.0):
    try:
        return float((text or u"").strip().replace(u",", u"."))
    except Exception:
        return default


def _fmt(v):
    v = float(v)
    return (u"%d" % v) if v == int(v) else (u"%g" % v)


# =================================================================
# Left / Right tree
# =================================================================
class SideTree(object):
    def __init__(self, owner, side, panel):
        self.o = owner
        self.side = side
        self.panel = panel
        self.rows = {}        # mk -> dict(model_cb, cats={ci: (cb, typepanel, arrow)}, types={(ci,tid): cb}, body, arrow)

    @property
    def sel(self):
        return self.o.test["setup"].setdefault(self.side, {})

    def build(self):
        self.panel.Children.Clear()
        self.rows = {}
        for m in self.o.models:
            info = self.o.scans.get(m.key)
            if info is None:
                continue
            cats, systems = info
            r = {"cats": {}, "types": {}}
            self.rows[m.key] = r
            # model row
            g = Grid()
            tmu._cols(g, [22, 26, "auto", "*"])
            g.Margin = Thickness(0, 2, 0, 2)
            arrow = self._arrow()
            g.Children.Add(arrow)
            cb = CheckBox()
            cb.Style = self.o.win.FindResource("Check")
            cb.VerticalAlignment = VerticalAlignment.Center
            Grid.SetColumn(cb, 1)
            g.Children.Add(cb)
            g.Children.Add(_tb(m.name, WHITE, 13.5, True, Thickness(4, 0, 10, 0), 2))
            if systems:
                ex = Button()
                ex.Style = self.o.win.FindResource("Count")
                ex.Content = u"Exclude ▾"
                ex.HorizontalAlignment = HorizontalAlignment.Left
                ex.ToolTip = u"Leave out pipes / ducts of some systems"
                Grid.SetColumn(ex, 3)
                ex.Click += self._exclude_handler(m.key, systems, ex)
                g.Children.Add(ex)
                r["exbtn"] = ex
            self.panel.Children.Add(g)
            body = StackPanel()
            body.Margin = Thickness(22, 0, 0, 4)
            self.panel.Children.Add(body)
            r["model_cb"], r["body"], r["arrow"] = cb, body, arrow
            cb.Click += self._model_click(m.key)
            arrow.Click += self._toggle(body, arrow)
            for ci, ci_info in sorted(cats.items(), key=lambda kv: kv[1]["name"]):
                cg = Grid()
                tmu._cols(cg, [22, 26, "*", 70])
                cg.Margin = Thickness(0, 1, 0, 1)
                ca = self._arrow(False)
                cg.Children.Add(ca)
                ccb = CheckBox()
                ccb.Style = self.o.win.FindResource("Check")
                ccb.VerticalAlignment = VerticalAlignment.Center
                Grid.SetColumn(ccb, 1)
                cg.Children.Add(ccb)
                cg.Children.Add(_tb(ci_info["name"], TEXT, 13, False, Thickness(4, 0, 0, 0), 2))
                cnt = _tb(str(ci_info["count"]), DIM, 11.5, col=3)
                cnt.HorizontalAlignment = HorizontalAlignment.Right
                cg.Children.Add(cnt)
                body.Children.Add(cg)
                tp = StackPanel()
                tp.Margin = Thickness(48, 0, 0, 2)
                tp.Visibility = Visibility.Collapsed
                body.Children.Add(tp)
                r["cats"][ci] = (ccb, tp, ca)
                ccb.Click += self._cat_click(m.key, ci)
                ca.Click += self._expand_cat(m.key, ci)
            if m.is_link:
                body.Visibility = Visibility.Collapsed
                arrow.Content = self._arrow_path(False)
        for mk in self.rows:
            self.refresh(mk)

    # --- small widgets ---
    def _arrow_path(self, open_):
        p = System.Windows.Shapes.Path()
        p.Data = System.Windows.Media.Geometry.Parse(u"M0,0 L8,0 L4,5 Z" if open_ else u"M0,0 L5,4 L0,8 Z")
        p.Fill = MUTED
        return p

    def _arrow(self, open_=True):
        b = Button()
        b.Style = self.o.win.FindResource("Plain")
        b.Width = 20
        b.Height = 22
        b.Content = self._arrow_path(open_)
        return b

    def _toggle(self, body, arrow):
        def h(s, a):
            opened = body.Visibility != Visibility.Visible
            body.Visibility = Visibility.Visible if opened else Visibility.Collapsed
            arrow.Content = self._arrow_path(opened)
        return h

    def _expand_cat(self, mk, ci):
        def h(s, a):
            cb, tp, ca = self.rows[mk]["cats"][ci]
            if tp.Visibility == Visibility.Visible:
                tp.Visibility = Visibility.Collapsed
                ca.Content = self._arrow_path(False)
                return
            if tp.Children.Count == 0:
                self._fill_types(mk, ci, tp)
            tp.Visibility = Visibility.Visible
            ca.Content = self._arrow_path(True)
        return h

    def _fill_types(self, mk, ci, tp):
        types = self.o.scans[mk][0][ci]["types"]
        for tid, (label, n) in sorted(types.items(), key=lambda kv: kv[1][0]):
            g = Grid()
            tmu._cols(g, [26, "*", 60])
            g.Margin = Thickness(0, 1, 0, 1)
            cb = CheckBox()
            cb.Style = self.o.win.FindResource("Check")
            cb.VerticalAlignment = VerticalAlignment.Center
            g.Children.Add(cb)
            g.Children.Add(_tb(label, MUTED, 12.5, False, Thickness(4, 0, 0, 0), 1))
            c = _tb(str(n), DIM, 11.5, col=2)
            c.HorizontalAlignment = HorizontalAlignment.Right
            g.Children.Add(c)
            tp.Children.Add(g)
            self.rows[mk]["types"][(ci, tid)] = cb
            cb.Click += self._type_click(mk, ci, tid)
        self.refresh(mk)

    # --- state ---
    def _cat_state(self, mk, ci):
        cs = self.sel.get(mk) or {}
        if str(ci) not in cs:
            return False
        ex = cs[str(ci)]
        if not ex:
            return True
        n = len(self.o.scans[mk][0][ci]["types"])
        return False if len(ex) >= n else None

    def refresh(self, mk):
        r = self.rows.get(mk)
        if r is None:
            return
        states = []
        for ci, (cb, tp, ca) in r["cats"].items():
            st = self._cat_state(mk, ci)
            cb.IsChecked = st
            states.append(st)
        ex = set((self.sel.get(mk) or {}).get(u"__", []))
        for (ci, tid), cb in r["types"].items():
            cs = (self.sel.get(mk) or {}).get(str(ci))
            cb.IsChecked = cs is not None and tid not in cs
        if states and all(s is True for s in states):
            r["model_cb"].IsChecked = True
        elif any(s is not False for s in states):
            r["model_cb"].IsChecked = None
        else:
            r["model_cb"].IsChecked = False
        exs = ((self.o.test["setup"].get("exclude") or {}).get(self.side) or {}).get(mk) or []
        if "exbtn" in r:
            r["exbtn"].Content = u"Exclude ({}) ▾".format(len(exs)) if exs else u"Exclude ▾"
        self.o.on_setup_changed()

    def _model_click(self, mk):
        def h(s, a):
            on = bool(s.IsChecked)
            if on:
                self.sel[mk] = dict((str(ci), []) for ci in self.o.scans[mk][0])
            else:
                self.sel.pop(mk, None)
            self.refresh(mk)
        return h

    def _cat_click(self, mk, ci):
        def h(s, a):
            cs = self.sel.setdefault(mk, {})
            if bool(s.IsChecked):
                cs[str(ci)] = []
            else:
                cs.pop(str(ci), None)
            if not cs:
                self.sel.pop(mk, None)
            self.refresh(mk)
        return h

    def _type_click(self, mk, ci, tid):
        def h(s, a):
            cs = self.sel.setdefault(mk, {})
            all_t = list(self.o.scans[mk][0][ci]["types"].keys())
            ex = set(cs.get(str(ci), all_t))
            if bool(s.IsChecked):
                ex.discard(tid)
            else:
                ex.add(tid)
            if len(ex) >= len(all_t):
                cs.pop(str(ci), None)
            else:
                cs[str(ci)] = sorted(ex)
            if not cs:
                self.sel.pop(mk, None)
            self.refresh(mk)
        return h

    def select_all(self, on):
        for mk in self.rows:
            if on:
                self.sel[mk] = dict((str(ci), []) for ci in self.o.scans[mk][0])
            else:
                self.sel.pop(mk, None)
            self.refresh(mk)

    def expand_all(self, on):
        for mk, r in self.rows.items():
            r["body"].Visibility = Visibility.Visible if on else Visibility.Collapsed
            r["arrow"].Content = self._arrow_path(on)
            if not on:
                for ci, (cb, tp, ca) in r["cats"].items():
                    tp.Visibility = Visibility.Collapsed
                    ca.Content = self._arrow_path(False)

    def _exclude_handler(self, mk, systems, btn):
        def h(s, a):
            exc = self.o.test["setup"].setdefault("exclude", {}).setdefault(self.side, {})
            cur = set(exc.get(mk) or [])
            lst = self.o.win.FindName("ExcludeList")
            lst.Children.Clear()
            for name in systems:
                sp = StackPanel()
                sp.Orientation = Orientation.Horizontal
                sp.Margin = Thickness(0, 3, 0, 3)
                cb = CheckBox()
                cb.Style = self.o.win.FindResource("Check")
                cb.IsChecked = name in cur
                cb.Tag = name
                sp.Children.Add(cb)
                sp.Children.Add(_tb(name, TEXT, 12.5, False, Thickness(8, 0, 0, 0)))
                lst.Children.Add(sp)

                def toggled(s2, a2, name=name):
                    vals = set(exc.get(mk) or [])
                    if bool(s2.IsChecked):
                        vals.add(name)
                    else:
                        vals.discard(name)
                    if vals:
                        exc[mk] = sorted(vals)
                    else:
                        exc.pop(mk, None)
                    self.refresh(mk)
                cb.Click += toggled
            pop = self.o.win.FindName("ExcludePop")
            pop.PlacementTarget = btn
            pop.IsOpen = True
        return h


# =================================================================
# Main window
# =================================================================
class ClashWindow(object):

    def __init__(self, doc, uidoc):
        self.doc = doc
        self.uidoc = uidoc
        self.bridge = Bridge()
        self.bridge.handler.on_error = self._on_error
        self.busy = False
        self.cancel = False
        self.loading = False
        self.dirty = False
        self.collapsed = set()
        self.view_settings = cm.load_view_settings()

        res = tmu._RES + tmu._EXTRA + _STYLES
        xaml = (_MAIN.replace(u"__RES__", res)
                .replace(u"__ICON__", ui.STATUS["clash"]["path"])
                .replace(u"__SIDE_LEFT__", _side_xaml(0, u"L", u"Left", u"side A", u"#4ADE80"))
                .replace(u"__SIDE_RIGHT__", _side_xaml(2, u"R", u"Right", u"side B", u"#F87171"))
                .replace(u"__SEARCH__", tmu._search(u"Search", u"Search ID, category, type, level, comment...")))
        self.win = XamlReader.Parse(xaml)
        tmu._owner_to_revit(self.win)
        try:
            wa = System.Windows.SystemParameters.WorkArea
            self.win.Height = min(self.win.Height, wa.Height - 8)
            self.win.Width = min(self.win.Width, wa.Width - 8)
        except Exception:
            pass
        f = self.f = self.win.FindName

        # data
        self.models = cm.list_models(doc)
        self.scans = {}
        for m in self.models:
            try:
                self.scans[m.key] = cm.scan_model(m)
            except Exception:
                pass
        self.data = cm.Store.load(doc)
        self.test = self._test_by_name(self.data.get("current")) or self.data["tests"][0]
        f("DocName").Text = u"{}   •   {} linked model(s)".format(doc.Title, len(self.models) - 1)

        self.left = SideTree(self, "left", f("LTree"))
        self.right = SideTree(self, "right", f("RTree"))

        # combos (loading=True: filling them must not overwrite the saved setup)
        self.loading = True
        _fill_combo(f("TypeCombo"), TYPES)
        _fill_combo(f("ScopeCombo"), SCOPES)
        _fill_combo(f("PrecCombo"), PRECISIONS)
        _fill_combo(f("GroupCombo"), GROUPS, u"Domains")
        _fill_combo(f("ShowCombo"), SHOWS, u"All")
        _fill_combo(f("ProgCombo"), [u"—"] + cm.STATUSES)
        self._fill_tests()

        # header + tabs
        f("Header").MouseLeftButtonDown += self._drag
        f("CloseBtn").Click += lambda s, a: self.close()
        for name, panel in ((u"TabSetup", u"SetupPanel"), (u"TabResults", u"ResultsPanel"), (u"TabView", u"ViewPanel")):
            f(name).Checked += self._tab_handler(panel)

        # tests
        f("TestCombo").SelectionChanged += self._on_test_pick
        f("NewTestBtn").Click += lambda s, a: self._new_test()
        f("RenTestBtn").Click += lambda s, a: self._rename_test()
        f("DupTestBtn").Click += lambda s, a: self._new_test(copy=True)
        f("DelTestBtn").Click += lambda s, a: self._delete_test()

        # setup
        for p, tree in ((u"L", self.left), (u"R", self.right)):
            f(p + u"All").Click += self._safe(tree.select_all, True)
            f(p + u"None").Click += self._safe(tree.select_all, False)
            f(p + u"Exp").Click += self._safe(tree.expand_all, True)
            f(p + u"Col").Click += self._safe(tree.expand_all, False)
        for n in (u"TypeCombo", u"ScopeCombo", u"PrecCombo"):
            f(n).SelectionChanged += lambda s, a: self._read_options()
        for n in (u"TolBox", u"ClearBox", u"MaxBox"):
            f(n).TextChanged += lambda s, a: self._read_options()
        f("ExactChk").Click += lambda s, a: self._read_options()
        f("RunBtn").Click += lambda s, a: self._run([self.test])
        f("RunAllBtn").Click += lambda s, a: self._run(list(self.data["tests"]))
        f("EstBtn").Click += lambda s, a: self._estimate()
        f("SaveSetupBtn").Click += lambda s, a: self._save_setup()
        f("LoadSetupBtn").Click += lambda s, a: self._load_setup()

        # results
        f("GroupCombo").SelectionChanged += lambda s, a: self._fill_results()
        f("ShowCombo").SelectionChanged += lambda s, a: self._fill_results()
        f("RevChk").Click += lambda s, a: self._fill_results()
        tmu._hook_search(f("Search"), f("SearchHint"), self._fill_results)
        f("ExpAllBtn").Click += lambda s, a: self._expand_groups(True)
        f("ColAllBtn").Click += lambda s, a: self._expand_groups(False)
        f("ClashList").SelectionChanged += lambda s, a: self._on_pick()
        f("ClashList").MouseDoubleClick += lambda s, a: self._open3d()
        f("ProgCombo").SelectionChanged += lambda s, a: self._set_progress()
        f("Open3DBtn").Click += lambda s, a: self._open3d()
        f("SelABtn").Click += lambda s, a: self._select(u"a")
        f("SelBBtn").Click += lambda s, a: self._select(u"b")
        f("SelABBtn").Click += lambda s, a: self._select(u"ab")
        f("ClearHlBtn").Click += lambda s, a: self._clear_highlights()
        f("RefreshBtn").Click += lambda s, a: self._run([self.test])
        f("ClearBtn").Click += lambda s, a: self._clear_results()
        f("ExportBtn").Click += self._export_menu
        f("ExXlsImg").Click += lambda s, a: self._export(u"xlsx", True)
        f("ExXls").Click += lambda s, a: self._export(u"xlsx", False)
        f("ExHtml").Click += lambda s, a: self._export(u"html", True)
        f("ExXml").Click += lambda s, a: self._export(u"xml", False)
        f("SaveNoteBtn").Click += lambda s, a: self._save_note()
        f("CancelBtn").Click += self._on_cancel

        # 3D view settings
        f("VsSaveBtn").Click += lambda s, a: self._vs_save()
        f("VsApplyBtn").Click += lambda s, a: self._vs_apply()
        f("VsResetBtn").Click += lambda s, a: self._vs_reset()

        self._build_head()
        self._load_test()
        self._build_view_settings()
        self.win.Closed += self._on_closed

    # =============================================================
    # basics
    # =============================================================
    def _safe(self, fn, *args):
        """Click handler that shows any error in the status line instead of failing silently."""
        def h(s, a):
            try:
                fn(*args)
            except Exception as ex:
                self.status(u"Error: {}".format(ex), True)
                try:
                    print(traceback.format_exc())
                except Exception:
                    pass
        return h

    def show(self):
        self.win.Show()

    def close(self):
        self.win.Close()

    def _drag(self, s, a):
        try:
            self.win.DragMove()
        except Exception:
            pass

    def _tab_handler(self, panel):
        def h(s, a):
            for p in (u"SetupPanel", u"ResultsPanel", u"ViewPanel"):
                self.f(p).Visibility = Visibility.Visible if p == panel else Visibility.Collapsed
        return h

    def _goto_results(self):
        self.f("TabResults").IsChecked = True

    def status(self, text, warn=False):
        st = self.f("Status")
        st.Text = text
        st.Foreground = ORANGE if warn else MUTED

    def _progress(self, i, n, text=u""):
        track, fill = self.f("BarTrack"), self.f("BarFill")
        if n:
            track.Visibility = Visibility.Visible
            w = track.ActualWidth or 196
            fill.Width = max(0.0, min(1.0, float(i) / n)) * w
        if text:
            self.status(text)
        pump()

    def _busy(self, on, text=u""):
        self.busy = on
        self.cancel = False
        self.f("CancelBtn").Visibility = Visibility.Visible if on else Visibility.Collapsed
        if not on:
            self.f("BarTrack").Visibility = Visibility.Hidden
            self.f("BarFill").Width = 0
        if text:
            self.status(text)
        pump()

    def _on_cancel(self, s, a):
        self.cancel = True
        self.status(u"Stopping...")

    def _on_error(self, ex, tb):
        self._busy(False)
        self.status(u"Something went wrong: {}".format(ex), True)
        try:
            print(tb)
        except Exception:
            pass

    def _check_doc(self, uiapp):
        d = uiapp.ActiveUIDocument
        if d is None or d.Document is None or not d.Document.Equals(self.doc):
            self.status(u"Switch back to '{}' in Revit first.".format(self.doc.Title), True)
            return None
        return d

    # =============================================================
    # tests
    # =============================================================
    def _test_by_name(self, name):
        for t in self.data["tests"]:
            if t.get("name") == name:
                return t
        return None

    def _fill_tests(self):
        was = self.loading
        self.loading = True
        _fill_combo(self.f("TestCombo"), [t["name"] for t in self.data["tests"]], self.test["name"])
        self.loading = was

    def _on_test_pick(self, s, a):
        if self.loading:
            return
        t = self._test_by_name(_combo_val(s))
        if t is not None and t is not self.test:
            self.test = t
            self.data["current"] = t["name"]
            self._load_test()

    def _ask_name(self, title, value):
        r = ui.ask_form(title, u"Name of the clash test", fields=[{"key": "name", "label": u"Name", "value": value}],
                        icon=u"clash", ok_text=u"OK")
        if not r:
            return None
        name = (r.get("name") or u"").strip()
        if not name:
            return None
        if self._test_by_name(name) is not None:
            self.status(u"A test called '{}' already exists.".format(name), True)
            return None
        return name

    def _new_test(self, copy=False):
        base = self.test["name"] + u" copy" if copy else u"Test {}".format(len(self.data["tests"]) + 1)
        name = self._ask_name(u"Duplicate test" if copy else u"New clash test", base)
        if not name:
            return
        t = cm.new_test(name)
        if copy:
            t["setup"] = json.loads(cm.dumps(self.test["setup"]))
        self.data["tests"].append(t)
        self.test = t
        self.data["current"] = name
        self._fill_tests()
        self._load_test()
        self._save_store()

    def _rename_test(self):
        name = self._ask_name(u"Rename test", self.test["name"])
        if not name:
            return
        self.test["name"] = name
        self.data["current"] = name
        self._fill_tests()
        self._save_store()

    def _delete_test(self):
        if len(self.data["tests"]) < 2:
            self.status(u"This is the only test; it can't be deleted.", True)
            return
        if not ui.confirm(u"Delete test", u"Delete '{}' and its results?".format(self.test["name"]),
                          ok_text=u"Delete", owner=self.win):
            return
        self.data["tests"].remove(self.test)
        self.test = self.data["tests"][0]
        self.data["current"] = self.test["name"]
        self._fill_tests()
        self._load_test()
        self._save_store()

    def _load_test(self):
        su = self.test.setdefault("setup", cm.default_setup())
        self.loading = True
        f = self.f
        _set_combo(f("TypeCombo"), su.get("type", u"Hard"))
        _set_combo(f("ScopeCombo"), su.get("scope", u"Whole model"))
        _set_combo(f("PrecCombo"), su.get("precision", u"Normal"))
        f("TolBox").Text = _fmt(su.get("tolerance", 0) or 0)
        f("ClearBox").Text = _fmt(su.get("clearance", 50) or 0)
        f("MaxBox").Text = _fmt(su.get("maxtime", 0) or 0)
        f("ExactChk").IsChecked = bool(su.get("exact", True))
        self.loading = False
        self.left.build()
        self.right.build()
        self._read_options()
        self._fill_results()

    def _read_options(self):
        if self.loading:
            return
        f = self.f
        su = self.test["setup"]
        su["type"] = _combo_val(f("TypeCombo")) or u"Hard"
        su["scope"] = _combo_val(f("ScopeCombo")) or u"Whole model"
        su["precision"] = _combo_val(f("PrecCombo")) or u"Normal"
        su["tolerance"] = max(0.0, _num(f("TolBox").Text, 0))
        su["clearance"] = max(0.0, _num(f("ClearBox").Text, 50))
        su["maxtime"] = max(0.0, _num(f("MaxBox").Text, 0))
        su["exact"] = bool(f("ExactChk").IsChecked)
        clear = su["type"] == u"Clearance"
        f("ClearBox").IsEnabled = clear
        f("ClearBox").Opacity = 1.0 if clear else 0.4
        f("ClearLabel").Opacity = 1.0 if clear else 0.4
        self.on_setup_changed()

    def on_setup_changed(self):
        if self.loading or not hasattr(self, "right"):
            return
        su = self.test["setup"]
        nl = sum(len(v) for v in (su.get("left") or {}).values())
        nr = sum(len(v) for v in (su.get("right") or {}).values())
        if not self.busy:
            self.status(u"Test '{}': {} categor{} on the left, {} on the right   •   {} test(s) in this model".format(
                self.test["name"], nl, u"y" if nl == 1 else u"ies", nr, len(self.data["tests"])))

    def _save_setup(self):
        from Microsoft.Win32 import SaveFileDialog
        dlg = SaveFileDialog()
        dlg.Filter = "Clash setup (*.json)|*.json"
        dlg.FileName = self.test["name"] + u".json"
        if not dlg.ShowDialog():
            return
        with open(dlg.FileName, "wb") as fh:
            fh.write(cm.dumps({"irontools_clash_setup": 1, "setup": self.test["setup"]}, indent=2).encode("utf-8"))
        self.status(u"Setup saved: {}".format(dlg.FileName))

    def _load_setup(self):
        from Microsoft.Win32 import OpenFileDialog
        dlg = OpenFileDialog()
        dlg.Filter = "Clash setup (*.json)|*.json"
        if not dlg.ShowDialog():
            return
        try:
            with open(dlg.FileName, "rb") as fh:
                d = json.loads(fh.read().decode("utf-8"))
            su = d.get("setup") or {}
            base = cm.default_setup()
            base.update(su)
            self.test["setup"] = base
            self._load_test()
            self.status(u"Setup loaded from {}".format(os.path.basename(dlg.FileName)))
        except Exception as ex:
            self.status(u"Could not read that file: {}".format(ex), True)

    # =============================================================
    # store (inside the model)
    # =============================================================
    def _save_store(self, then=None):
        data = self.data

        def job(uiapp):
            t = cm.DB.Transaction(self.doc, "IronTools: Clash Manager data")
            t.Start()
            try:
                cm.Store.save(self.doc, data)
                t.Commit()
                self.dirty = False
            except Exception:
                if t.HasStarted() and not t.HasEnded():
                    t.RollBack()
                raise
            if then is not None:
                then()
        self.bridge.run(job)

    # =============================================================
    # run / estimate
    # =============================================================
    def _has_sides(self, test):
        su = test["setup"]
        if su.get("type") == u"Duplicates":
            return bool(su.get("left"))
        return bool(su.get("left")) and bool(su.get("right"))

    def _run(self, tests):
        if self.busy:
            return
        tests = [t for t in tests if self._has_sides(t)]
        if not tests:
            self.status(u"Tick at least one category on the Left and on the Right first.", True)
            return
        self._busy(True, u"Running...")

        def job(uiapp):
            ud = self._check_doc(uiapp)
            if ud is None:
                self._busy(False)
                return
            user = uiapp.Application.Username
            sel = cm.current_selection(ud)
            view = ud.ActiveView
            msgs = []
            for k, t in enumerate(tests):
                pre = u"[{}/{}] {}: ".format(k + 1, len(tests), t["name"]) if len(tests) > 1 else u""
                r = cm.run_test(self.doc, t["setup"], view, sel,
                                progress=lambda i, n, txt, pre=pre: self._progress(i, n, pre + txt),
                                cancelled=lambda: self.cancel)
                nn, na, nr = cm.merge_run(t, r.clashes, r.partial, user)
                msgs.append(u"{}{} clashes ({} new, {} resolved) in {:.1f} s{}".format(
                    pre, len(r.clashes), nn, nr, r.seconds, u" — " + r.message if r.message else u""))
                if self.cancel:
                    break
            t = cm.DB.Transaction(self.doc, "IronTools: Clash Manager data")
            t.Start()
            cm.Store.save(self.doc, self.data)
            t.Commit()
            self._busy(False)
            self._fill_results()
            self._goto_results()
            self.status(u"   •   ".join(msgs))
        self.bridge.run(job)

    def _estimate(self):
        if self.busy:
            return
        if not self._has_sides(self.test):
            self.status(u"Tick at least one category on the Left and on the Right first.", True)
            return
        self._busy(True, u"Estimating...")

        def job(uiapp):
            ud = self._check_doc(uiapp)
            if ud is None:
                self._busy(False)
                return
            nl, pairs = cm.estimate(self.doc, self.test["setup"], ud.ActiveView, cm.current_selection(ud))
            self._busy(False)
            self.status(u"Estimate: {} element(s) on the left, {} candidate pair(s) whose boxes touch "
                        u"(the real clashes are usually fewer).".format(nl, pairs))
        self.bridge.run(job)

    # =============================================================
    # results list
    # =============================================================
    def _build_head(self):
        g = self.f("HeadRow")
        tmu._cols(g, [72, 96, "*", "*", 90, 80, 86, 110, 100])
        for i, t in enumerate([u"ID", u"Status", u"Element A", u"Element B", u"Level", u"Grid", u"Distance",
                               u"Found", u"Assigned"]):
            g.Children.Add(_tb(t, MUTED, 12, col=i))
        self.head_a = g.Children[2]
        self.head_b = g.Children[3]

    def _group_key(self, rec, a, b):
        g = _combo_val(self.f("GroupCombo"))
        pair_c = u"{} × {}".format(a.get("cat"), b.get("cat"))
        pair_d = u"{} × {}".format(a.get("domain"), b.get("domain"))
        lv = rec.get("level") or u"(no level)"
        if g == u"Domains":
            return pair_d
        if g == u"Categories":
            return pair_c
        if g == GROUPS[3]:
            return u"{}   ›   {}".format(lv, pair_c)
        if g == GROUPS[4]:
            return u"{}   ›   {}".format(lv, pair_d)
        if g == u"Status":
            return rec.get("status")
        if g == u"Grid location":
            return u"{} : {}".format(rec.get("grid") or u"-", lv)
        return None

    def _visible_rows(self):
        show = _combo_val(self.f("ShowCombo")) or u"All"
        q = (self.f("Search").Text or u"").strip().lower()
        out = []
        for rec in (self.test.get("clashes") or {}).values():
            st = rec.get("status")
            if show == u"Unresolved" and st in (u"Resolved", u"Approved"):
                continue
            if show not in (u"All", u"Unresolved") and st != show:
                continue
            if q:
                hay = u" ".join([rec.get("id", u""), st or u"", rec.get("level") or u"", rec.get("grid") or u"",
                                 rec.get("comment") or u"", rec.get("assigned") or u"",
                                 cm._side_text(rec["a"]), cm._side_text(rec["b"]),
                                 str(rec["a"].get("id")), str(rec["b"].get("id"))]).lower()
                if q not in hay:
                    continue
            out.append(rec)
        out.sort(key=lambda r: r.get("id", u""))
        return out

    def _stats(self):
        p = self.f("StatPanel")
        p.Children.Clear()
        c = cm.counts(self.test)
        for s in cm.STATUSES:
            b = Button()
            b.Style = self.win.FindResource("Plain")
            b.Margin = Thickness(0, 0, 10, 0)
            bd = Border()
            bd.CornerRadius = System.Windows.CornerRadius(12)
            bd.Background = _brush(u"#151F35")
            bd.Padding = Thickness(14, 7, 16, 7)
            sp = StackPanel()
            sp.Orientation = Orientation.Horizontal
            sp.Children.Add(_tb(str(c.get(s, 0)), _brush(ST_COL[s]), 18, True, Thickness(0, 0, 8, 0), trim=False))
            sp.Children.Add(_tb(s, MUTED, 12.5, trim=False))
            bd.Child = sp
            b.Content = bd
            b.ToolTip = u"Show only {}".format(s)
            b.Click += (lambda st: lambda s2, a2: _set_combo(self.f("ShowCombo"), st))(s)
            p.Children.Add(b)
        runs = self.test.get("runs") or []
        self.f("RunInfo").Text = (u"Run {} • {} • {} found".format(runs[-1]["n"], runs[-1]["date"],
                                                                             runs[-1]["found"])
                                  if runs else u"Not run yet")

    def _pill(self, status):
        bd = Border()
        bd.CornerRadius = System.Windows.CornerRadius(9)
        col = ST_COL.get(status, u"#55607A")
        bd.Background = _brush(u"#33" + col.lstrip(u"#"))
        bd.Padding = Thickness(9, 2, 9, 2)
        bd.HorizontalAlignment = HorizontalAlignment.Left
        bd.Child = _tb(status, _brush(col), 11.5, True, trim=False)
        Grid.SetColumn(bd, 1)
        return bd

    def _fill_results(self):
        if self.loading or not hasattr(self, "head_a"):
            return
        lst = self.f("ClashList")
        keep = set(it.Tag[1] for it in lst.SelectedItems if it.Tag and it.Tag[0] == u"c")
        rev = bool(self.f("RevChk").IsChecked)
        self.head_a.Text = u"Element B (left)" if rev else u"Element A"
        self.head_b.Text = u"Element A (right)" if rev else u"Element B"
        self._stats()
        rows = self._visible_rows()
        groups = {}
        order = []
        for rec in rows:
            a, b = (rec["b"], rec["a"]) if rev else (rec["a"], rec["b"])
            k = self._group_key(rec, a, b)
            if k not in groups:
                groups[k] = []
                order.append(k)
            groups[k].append((rec, a, b))
        order.sort(key=lambda k: k or u"")
        self.loading = True
        lst.Items.Clear()
        row_style = self.win.FindResource("Row")
        for k in order:
            if k is not None:
                it = ListBoxItem()
                it.Style = row_style
                it.Tag = (u"g", k)
                g = Grid()
                tmu._cols(g, [18, "*", 80])
                g.Children.Add(_tb(u"▸" if k in self.collapsed else u"▾", PURPLE, 12))
                g.Children.Add(_tb(k, _brush(u"#C9B8FF"), 13, True, col=1))
                n = _tb(u"{} clash{}".format(len(groups[k]), u"" if len(groups[k]) == 1 else u"es"), MUTED, 12, col=2)
                n.HorizontalAlignment = HorizontalAlignment.Right
                g.Children.Add(n)
                it.Content = g
                lst.Items.Add(it)
                if k in self.collapsed:
                    continue
            for rec, a, b in groups[k]:
                it = ListBoxItem()
                it.Style = row_style
                it.Tag = (u"c", rec["key"])
                g = Grid()
                tmu._cols(g, [72, 96, "*", "*", 90, 80, 86, 110, 100])
                g.Children.Add(_tb(rec.get("id", u""), TEXT, 12.5, True))
                g.Children.Add(self._pill(rec.get("status", u"New")))
                ta = _tb(cm._side_text(a), TEXT, 12.5, col=2)
                ta.ToolTip = u"{}  •  {}  •  id {}".format(a.get("model"), a.get("sys") or a.get("domain"),
                                                                    a.get("id"))
                tb_ = _tb(cm._side_text(b), TEXT, 12.5, col=3)
                tb_.ToolTip = u"{}  •  {}  •  id {}".format(b.get("model"), b.get("sys") or b.get("domain"),
                                                                     b.get("id"))
                ta.Margin = tb_.Margin = Thickness(0, 0, 10, 0)
                g.Children.Add(ta)
                g.Children.Add(tb_)
                g.Children.Add(_tb(rec.get("level") or u"", MUTED, 12, col=4))
                g.Children.Add(_tb(rec.get("grid") or u"", MUTED, 12, col=5))
                d = rec.get("dist_mm")
                g.Children.Add(_tb(u"{:g} mm".format(d) if d is not None else u"", MUTED, 12, col=6))
                g.Children.Add(_tb(rec.get("found_date", u""), DIM, 11.5, col=7))
                g.Children.Add(_tb(rec.get("assigned") or u"", MUTED, 12, col=8))
                it.Content = g
                lst.Items.Add(it)
                if rec["key"] in keep:
                    it.IsSelected = True
        self.loading = False
        has = bool(self.test.get("clashes"))
        e = self.f("EmptyHint")
        e.Visibility = Visibility.Collapsed if rows else Visibility.Visible
        e.Text = (u"No clashes match this filter." if has else
                  u"No run yet — pick categories for each side and press Run.")
        self._on_pick()

    def _expand_groups(self, on):
        if on:
            self.collapsed = set()
        else:
            self.collapsed = set(it.Tag[1] for it in self.f("ClashList").Items if it.Tag[0] == u"g")
        self._fill_results()

    def _selected(self):
        cl = self.test.get("clashes") or {}
        out = []
        for it in self.f("ClashList").SelectedItems:
            if it.Tag and it.Tag[0] == u"c" and it.Tag[1] in cl:
                out.append(cl[it.Tag[1]])
        return out

    def _on_pick(self):
        if self.loading:
            return
        lst = self.f("ClashList")
        # a click on a group header opens / closes it
        for it in list(lst.SelectedItems):
            if it.Tag and it.Tag[0] == u"g":
                k = it.Tag[1]
                if k in self.collapsed:
                    self.collapsed.discard(k)
                else:
                    self.collapsed.add(k)
                self._fill_results()
                return
        sel = self._selected()
        f = self.f
        if len(sel) == 1:
            r = sel[0]
            rev = bool(f("RevChk").IsChecked)
            a, b = (r["b"], r["a"]) if rev else (r["a"], r["b"])
            f("DetTitle").Text = u"{}   •   {}".format(r["id"], r.get("status"))
            f("DetA").Text = u"A  {}  •  {}  •  id {}".format(cm._side_text(a), a.get("model"), a.get("id"))
            f("DetB").Text = u"B  {}  •  {}  •  id {}".format(cm._side_text(b), b.get("model"), b.get("id"))
            extra = u""
            if r.get("approved_by"):
                extra = u"   •   approved by {} {}".format(r["approved_by"], r.get("approved_date", u""))
            f("DetInfo").Text = u"Level {}   •   grid {}   •   {} mm   •   found {}{}".format(
                r.get("level") or u"-", r.get("grid") or u"-", r.get("dist_mm"), r.get("found_date"), extra)
            f("AssignBox").Text = r.get("assigned") or u""
            f("CommentBox").Text = r.get("comment") or u""
        else:
            f("DetTitle").Text = u"{} clashes selected".format(len(sel)) if sel else u"Select a clash"
            f("DetA").Text = f("DetB").Text = f("DetInfo").Text = u""
            f("AssignBox").Text = u""
            f("CommentBox").Text = u""

    def _set_progress(self):
        if self.loading:
            return
        st = _combo_val(self.f("ProgCombo"))
        if st not in cm.STATUSES:
            return
        sel = self._selected()
        if sel:
            user = u""
            try:
                user = self.doc.Application.Username
            except Exception:
                pass
            for r in sel:
                r["status"] = st
                if st == u"Approved":
                    r["approved_by"] = user
                    r["approved_date"] = cm.now_text()
            self._fill_results()
            self._save_store()
            self.status(u"{} clash(es) set to {}".format(len(sel), st))
        else:
            self.status(u"Select clashes first, then pick a status.", True)
        self.loading = True
        self.f("ProgCombo").SelectedIndex = 0
        self.loading = False

    def _save_note(self):
        sel = self._selected()
        if not sel:
            self.status(u"Select a clash first.", True)
            return
        a = self.f("AssignBox").Text or u""
        c = self.f("CommentBox").Text or u""
        for r in sel:
            r["assigned"] = a
            if len(sel) == 1 or c:
                r["comment"] = c
        self._fill_results()
        self._save_store()
        self.status(u"Note saved on {} clash(es)".format(len(sel)))

    def _clear_results(self):
        if not self.test.get("clashes"):
            return
        if not ui.confirm(u"Clear results", u"Delete all results and the run history of '{}'?".format(
                self.test["name"]), details=[u"The setup is kept."], ok_text=u"Clear", owner=self.win):
            return
        self.test["clashes"] = {}
        self.test["runs"] = []
        self.test["next"] = 1
        self._fill_results()
        self._save_store()

    # =============================================================
    # Revit actions
    # =============================================================
    def _open3d(self):
        sel = self._selected()
        if not sel:
            self.status(u"Select a clash first.", True)
            return
        rec = sel[0]
        vs = self.view_settings
        rev = bool(self.f("RevChk").IsChecked)

        def job(uiapp):
            ud = self._check_doc(uiapp)
            if ud is None:
                return
            view, box = cm.show_clash(ud, rec, vs, rev)
            if ud.ActiveView.Id != view.Id:
                ud.ActiveView = view
            if vs.get("zoom", True):
                cm.zoom_to(ud, view, box)
                # a view that was just opened only accepts the zoom on the next idle moment
                self.bridge.run(lambda app: cm.zoom_to(app.ActiveUIDocument, view, box))
            self.status(u"{}: A in {}, B in {} — view '{}'".format(
                rec["id"], self._color_name(vs.get("color_a")), self._color_name(vs.get("color_b")), cm.VIEW_NAME))
        self.bridge.run(job)

    def _color_name(self, hexs):
        for h, n in COLORS:
            if h.lower() == (hexs or u"").lower():
                return n.lower()
        return hexs

    def _select(self, which):
        sel = self._selected()
        if not sel:
            self.status(u"Select a clash first.", True)
            return
        rev = bool(self.f("RevChk").IsChecked)
        sides = []
        for r in sel:
            a, b = (r["b"], r["a"]) if rev else (r["a"], r["b"])
            if u"a" in which:
                sides.append(a)
            if u"b" in which:
                sides.append(b)

        def job(uiapp):
            ud = self._check_doc(uiapp)
            if ud is None:
                return
            n = cm.select_side(ud, sides)
            self.status(u"{} element(s) selected in Revit".format(n))
        self.bridge.run(job)

    def _clear_highlights(self):
        def job(uiapp):
            t = cm.DB.Transaction(self.doc, "IronTools: clear clash highlights")
            t.Start()
            n = cm.clear_highlights(self.doc)
            v = cm.clash_view(self.doc, create=False)
            if v is not None:
                try:
                    v.IsSectionBoxActive = False
                except Exception:
                    pass
            t.Commit()
            self.status(u"Highlights cleared ({})".format(n))
        self.bridge.run(job)

    # =============================================================
    # export
    # =============================================================
    def _export_menu(self, s, a):
        pop = self.f("ExportPop")
        pop.PlacementTarget = s
        pop.IsOpen = True

    def _export(self, kind, images):
        self.f("ExportPop").IsOpen = False
        rows = self._visible_rows()
        if not rows:
            self.status(u"Nothing to export (check the Show filter).", True)
            return
        from Microsoft.Win32 import SaveFileDialog
        dlg = SaveFileDialog()
        ext = {u"xlsx": u"Excel (*.xlsx)|*.xlsx", u"html": u"HTML (*.html)|*.html",
               u"xml": u"Navisworks XML (*.xml)|*.xml"}[kind]
        dlg.Filter = ext
        safe = u"".join(ch for ch in self.test["name"] if ch.isalnum() or ch in u" -_")
        dlg.FileName = u"Clash report - {}.{}".format(safe, kind)
        if not dlg.ShowDialog():
            return
        path = dlg.FileName
        if kind == u"xml":
            cm.export_nwxml(path, self.doc.Title, self.test, rows)
            self._done_export(path)
            return
        if not images:
            cm.export_excel(path, self.doc.Title, self.test, rows, {})
            self._done_export(path)
            return
        vs = self.view_settings
        rev = bool(self.f("RevChk").IsChecked)
        self._busy(True, u"Taking pictures...")

        def job(uiapp):
            ud = self._check_doc(uiapp)
            if ud is None:
                self._busy(False)
                return
            folder = os.path.splitext(path)[0] + u" - images"
            if not os.path.isdir(folder):
                os.makedirs(folder)
            imgs = {}
            for i, rec in enumerate(rows):
                if self.cancel:
                    break
                self._progress(i, len(rows), u"Picture {} of {}  ({})".format(i + 1, len(rows), rec["id"]))
                try:
                    view, box = cm.show_clash(ud, rec, vs, rev)
                    cm.crop_to_box(self.doc, view, box)
                    p = cm.export_view_image(self.doc, view, folder, rec["id"])
                    if p:
                        imgs[rec["id"]] = p
                except Exception:
                    pass
            v = cm.clash_view(self.doc, create=False)
            if v is not None:
                cm.crop_to_box(self.doc, v, None, on=False)
            t = cm.DB.Transaction(self.doc, "IronTools: clear clash highlights")
            t.Start()
            cm.clear_highlights(self.doc)
            t.Commit()
            self._busy(False)
            if kind == u"xlsx":
                cm.export_excel(path, self.doc.Title, self.test, rows, imgs)
            else:
                cm.export_html(path, self.doc.Title, self.test, rows, imgs)
            self._done_export(path, len(imgs))
        self.bridge.run(job)

    def _done_export(self, path, n_img=None):
        self.status(u"Report saved: {}{}".format(path, u"  ({} pictures)".format(n_img) if n_img is not None else u""))
        try:
            os.startfile(path)
        except Exception:
            pass

    # =============================================================
    # 3D view settings tab
    # =============================================================
    def _row(self, label, content, hint=None):
        g = Grid()
        tmu._cols(g, [210, "*"])
        g.Margin = Thickness(0, 7, 0, 7)
        sp = StackPanel()
        sp.VerticalAlignment = VerticalAlignment.Center
        sp.Children.Add(_tb(label, TEXT, 13.5, True, trim=False))
        if hint:
            h = _tb(hint, DIM, 11.5, trim=False)
            h.TextWrapping = TextWrapping.Wrap
            sp.Children.Add(h)
        g.Children.Add(sp)
        Grid.SetColumn(content, 1)
        g.Children.Add(content)
        self.f("ViewRows").Children.Add(g)
        return g

    def _picks(self, key, values, group):
        wp = WrapPanel()
        cur = self.view_settings.get(key)
        for v in values:
            rb = RadioButton()
            rb.Style = self.win.FindResource("Pick")
            rb.GroupName = group
            rb.Content = v
            rb.IsChecked = (v == cur)
            rb.Checked += (lambda val: lambda s, a: self.view_settings.__setitem__(key, val))(v)
            wp.Children.Add(rb)
        return wp

    def _color_picks(self, key, group):
        wp = WrapPanel()
        cur = (self.view_settings.get(key) or u"").lower()
        for hexs, name in COLORS:
            rb = RadioButton()
            rb.Style = self.win.FindResource("Pick")
            rb.GroupName = group
            sp = StackPanel()
            sp.Orientation = Orientation.Horizontal
            dot = System.Windows.Shapes.Ellipse()
            dot.Width = dot.Height = 12
            dot.Fill = _brush(hexs)
            dot.Margin = Thickness(0, 0, 6, 0)
            sp.Children.Add(dot)
            sp.Children.Add(_tb(name, None, 12.5, trim=False))
            rb.Content = sp
            rb.IsChecked = hexs.lower() == cur
            rb.Checked += (lambda val: lambda s, a: self.view_settings.__setitem__(key, val))(hexs)
            wp.Children.Add(rb)
        return wp

    def _num_field(self, key, unit):
        sp = StackPanel()
        sp.Orientation = Orientation.Horizontal
        tb = System.Windows.Controls.TextBox()
        tb.Style = self.win.FindResource("Field")
        tb.Width = 110
        tb.Text = _fmt(self.view_settings.get(key) or 0)

        def ch(s, a):
            self.view_settings[key] = max(0.0, _num(s.Text, 0))
        tb.TextChanged += ch
        sp.Children.Add(tb)
        sp.Children.Add(_tb(unit, MUTED, 12.5, margin=Thickness(10, 0, 0, 0)))
        return sp

    def _toggle(self, key, text):
        cb = CheckBox()
        cb.Style = self.win.FindResource("Toggle")
        cb.HorizontalAlignment = HorizontalAlignment.Left
        cb.Content = _tb(text, _brush(u"#C8D0E2"), 13, trim=False)
        cb.IsChecked = bool(self.view_settings.get(key))
        cb.Click += lambda s, a: self.view_settings.__setitem__(key, bool(s.IsChecked))
        return cb

    def _check_list(self, key, items):
        """items: [(value, label)]; settings[key] holds the TICKED values."""
        wp = WrapPanel()
        cur = set(self.view_settings.get(key) or [])
        for val, label in items:
            sp = StackPanel()
            sp.Orientation = Orientation.Horizontal
            sp.Margin = Thickness(0, 4, 18, 4)
            cb = CheckBox()
            cb.Style = self.win.FindResource("Check")
            cb.IsChecked = val in cur
            sp.Children.Add(cb)
            sp.Children.Add(_tb(label, TEXT, 12.5, margin=Thickness(7, 0, 0, 0), trim=False))

            def h(s, a, val=val):
                vals = set(self.view_settings.get(key) or [])
                if bool(s.IsChecked):
                    vals.add(val)
                else:
                    vals.discard(val)
                self.view_settings[key] = sorted(vals)
            cb.Click += h
            wp.Children.Add(sp)
        return wp

    def _build_view_settings(self):
        self.f("ViewRows").Children.Clear()
        title = _tb(u"The clash view: '{}'".format(cm.VIEW_NAME), WHITE, 15, True, trim=False)
        title.Margin = Thickness(0, 0, 0, 2)
        self.f("ViewRows").Children.Add(title)
        sub = _tb(u"Applied every time a clash is opened in 3D or pictured for a report. "
                  u"'Save as default' keeps it until you change it again.", MUTED, 12.5, trim=False)
        sub.TextWrapping = TextWrapping.Wrap
        sub.Margin = Thickness(0, 0, 0, 10)
        self.f("ViewRows").Children.Add(sub)
        vs = self.view_settings

        # --- what controls the view: IronTools settings or the user's own 3D view template ---
        mode_panel = WrapPanel()
        for val, label in ((u"settings", u"IronTools settings"), (u"template", u"My 3D view template")):
            rb = RadioButton()
            rb.Style = self.win.FindResource("Pick")
            rb.GroupName = u"vs_mode"
            rb.Content = label
            rb.IsChecked = (vs.get("mode", u"settings") == val)
            rb.Checked += (lambda v: lambda s, a: self._set_vs_mode(v))(val)
            mode_panel.Children.Add(rb)
        self._row(u"Display controlled by", mode_panel)

        tpls = cm.list_3d_templates(self.doc)
        if tpls:
            cb = System.Windows.Controls.ComboBox()
            cb.Style = self.win.FindResource("Combo")
            cb.Width = 320
            cb.HorizontalAlignment = HorizontalAlignment.Left
            cur = vs.get("template") if vs.get("template") in tpls else tpls[0]
            vs["template"] = cur
            _fill_combo(cb, tpls, cur)
            cb.SelectionChanged += lambda s, a: vs.__setitem__("template", _combo_val(s) or u"")
            tpl_ctrl = cb
        else:
            tpl_ctrl = _tb(u"No 3D view templates in this project yet. Make one in Revit "
                           u"(View > View Templates > Manage), then reopen Clash Manager.", ORANGE, 12.5, trim=False)
            tpl_ctrl.TextWrapping = TextWrapping.Wrap
        self.tpl_row = self._row(u"3D view template", tpl_ctrl,
                                 u"it decides what shows: levels, scope boxes, categories, filters, links, style. "
                                 u"Keep Generic Models visible in it: the A / B colours are drawn there.")

        # --- always used, in both modes ---
        self._row(u"Element A colour", self._color_picks("color_a", u"vs_ca"), u"left side")
        self._row(u"Element B colour", self._color_picks("color_b", u"vs_cb"), u"right side")
        self._row(u"Section box margin", self._num_field("margin_mm", u"mm around the clash"))
        self._row(u"Zoom to the clash", self._toggle("zoom", u"Zoom the view onto the section box"))

        # --- IronTools settings (not used when the template is in charge) ---
        head = _tb(u"IronTools settings", WHITE, 14, True, trim=False)
        head.Margin = Thickness(0, 14, 0, 2)
        self.f("ViewRows").Children.Add(head)
        rows = [head]
        rows.append(self._row(u"Visual style", self._picks("style", [u"Wireframe", u"Hidden line", u"Shaded",
                                                                      u"Consistent colors", u"Realistic"], u"vs_style")))
        rows.append(self._row(u"Detail level", self._picks("detail", [u"Coarse", u"Medium", u"Fine"], u"vs_detail")))
        rows.append(self._row(u"Everything else", self._toggle("halftone", u"Halftone")))
        rows.append(self._row(u"Transparency", self._num_field("transparency", u"% for everything else (0 = solid)")))
        rows.append(self._row(u"Show other elements", self._toggle("show_others", u"On (off = only the clashing pair)")))
        links = sorted(set(m.name for m in self.models if m.is_link))
        if links:
            rows.append(self._row(u"Hide these links", self._check_list("hide_links", [(n, n) for n in links])))
        cats = {}
        for mk, (cs, _s) in self.scans.items():
            for ci, info in cs.items():
                cats[ci] = info["name"]
        gm = int(cm.DB.BuiltInCategory.OST_GenericModel)
        items = sorted([(ci, n) for ci, n in cats.items() if ci != gm], key=lambda x: x[1])
        rows.append(self._row(u"Hide categories", self._check_list("hide_cats", items)))
        self.settings_rows = rows
        self._set_vs_mode(vs.get("mode", u"settings"))

    def _set_vs_mode(self, mode):
        """Dim the part of the tab that is not in charge."""
        self.view_settings["mode"] = mode
        tpl = mode == u"template"
        for r in getattr(self, "settings_rows", []):
            r.IsEnabled = not tpl
            r.Opacity = 0.35 if tpl else 1.0
        if getattr(self, "tpl_row", None) is not None:
            self.tpl_row.IsEnabled = tpl
            self.tpl_row.Opacity = 1.0 if tpl else 0.35

    def _vs_save(self):
        try:
            cm.save_view_settings(self.view_settings)
            self.status(u"3D view settings saved. They stay until you change them.")
        except Exception as ex:
            self.status(u"Could not save the settings: {}".format(ex), True)

    def _vs_apply(self):
        vs = dict(self.view_settings)

        def job(uiapp):
            t = cm.DB.Transaction(self.doc, "IronTools: clash view settings")
            t.Start()
            v = cm.clash_view(self.doc)
            cm.apply_view_settings(self.doc, v, vs, force=True)
            t.Commit()
            self.status(u"Settings applied to '{}'".format(cm.VIEW_NAME))
        self.bridge.run(job)

    def _vs_reset(self):
        self.view_settings = dict(cm.VIEW_DEFAULTS)
        self._build_view_settings()
        self.status(u"Back to the default settings (press 'Save as default' to keep them).")

    # =============================================================
    # closing
    # =============================================================
    def _on_closed(self, s, a):
        data = self.data

        def job(uiapp):
            t = cm.DB.Transaction(self.doc, "IronTools: Clash Manager data")
            t.Start()
            try:
                cm.Store.save(self.doc, data)
                cm.clear_highlights(self.doc)
                t.Commit()
            except Exception:
                if t.HasStarted() and not t.HasEnded():
                    t.RollBack()
        try:
            if self.doc.IsValidObject:
                self.bridge.run(job)
        except Exception:
            pass
