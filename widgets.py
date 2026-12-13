"""Shared GTK 3 controls and ALPHA's local theme."""

from pathlib import Path

import gi
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gdk, GdkPixbuf, Gtk, Pango

HERE = Path(__file__).resolve().parent
ICON = str(HERE / 'assets/alpha7-metal.png')


def logo(size, style='Metallic'):
    path = ICON if style == 'Metallic' else str(HERE / 'assets/alpha7-icon.png')
    pixels = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size * 2, size * 2, True)
    image = Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixels, 2, None))
    image.get_accessible().set_name('Alpha 7 Esports')
    return image


def label(text, name, width=0, lines=0):
    widget = Gtk.Label(label=text, xalign=0)
    widget.set_name(name)
    widget.set_line_wrap(True)
    widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if width:
        widget.set_max_width_chars(width)
    if lines:
        widget.set_lines(lines)
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    return widget


def icon(button, name):
    button.set_image(Gtk.Image.new_from_icon_name(name + '-symbolic', Gtk.IconSize.BUTTON))


def button(name, hint, call):
    widget = Gtk.Button(valign=Gtk.Align.CENTER)
    icon(widget, name)
    widget.get_accessible().set_name(hint)
    widget.set_tooltip_text(hint)
    widget.connect('clicked', lambda _: call())
    return widget


def action(text, call, name='action'):
    widget = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
    widget.set_name(name)
    widget.connect('clicked', lambda _: call())
    return widget


def column(name='', gap=0, **kwargs):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=gap, **kwargs)
    if name:
        box.set_name(name)
    return box


def scroll(child, maximum=0):
    pane = Gtk.ScrolledWindow()
    pane.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    if maximum:
        pane.set_propagate_natural_height(True)
        pane.set_max_content_height(maximum)
    pane.add(child)
    return pane


def theme(provider, prefs):
    base, panel = {'Carbon': ('#080808', '#171717'), 'Graphite': ('#171819', '#26282b'),
                   'Midnight': ('#090d16', '#18202e')}[prefs['theme']]
    css = (HERE / 'style.css').read_text().replace('#080808', base).replace('#171717', panel)
    css = css.replace('#ff8c00', prefs['accent']).replace('16px /* body */', f"{prefs['font']}px")
    if prefs['motion'] == 'Still':
        css += '\n#card *, #archive * { animation: none; transition: none; }'
    provider.load_from_data(css.encode())
