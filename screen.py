"""Read exposed labels in the active window. Only explicit requests draw a marker."""

import re
import json
import unicodedata

import gi
from gi.repository import GLib


def target_for(text):
    match = re.fullmatch(r'(?:alpha[, ]+)?(?:please )?(?:point (?:me )?(?:at|to)|highlight|ping|put a (?:box|square) around|show me where) (?:the )?(.+?)(?: (?:is|on (?:my |the )?screen))?[.!?]*',
                         text.strip(), re.I)
    if match:
        return re.sub(r' (?:button|menu|tab|link)$', '', match[1], flags=re.I).strip(' "“”')


def marker_mode(text, default):
    text = re.sub(r'^(?:alpha[, ]+)?(?:please )?', '', text.strip(), flags=re.I)
    if re.match(r'ping\s', text, re.I):
        return 'Ping'
    if re.match(r'put a (?:box|square) around ', text, re.I):
        return 'Box'
    return default


def normalized(text):
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', text).casefold()))


def controls():
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi
    Atspi.set_timeout(250, 500)
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(i)
            if not app or 'alpha' in (app.get_name() or '').casefold():
                continue
            for j in range(app.get_child_count()):
                root = app.get_child_at_index(j)
                if not root or not root.get_state_set().contains(Atspi.StateType.ACTIVE):
                    continue
                stack = [root]
                for _ in range(1400):
                    if not stack:
                        break
                    node = stack.pop()
                    if not node or node.get_role() == Atspi.Role.PASSWORD_TEXT:
                        continue
                    if node.get_state_set().contains(Atspi.StateType.SHOWING):
                        name = (node.get_name() or '').strip()
                        if name:
                            yield name[:300], node
                    stack.extend(node.get_child_at_index(k) for k in reversed(range(min(120,node.get_child_count()))))
                return
        except GLib.Error:
            continue


def visible_labels():
    return '\n'.join(dict.fromkeys(text for text, _ in controls()))[:4500]


def locate(label):
    matches = []
    for name, node in controls():
        if normalized(name) != normalized(label):
            continue
        from gi.repository import Atspi
        try:
            box = node.get_extents(Atspi.CoordType.SCREEN)
            if box.width > 0 and box.height > 0 and max(abs(box.x), abs(box.y)) < 50000:
                matches.append((box.x, box.y, box.width, box.height))
        except GLib.Error:
            continue
    return matches[0] if len(set(matches)) == 1 else None


def ocr_match(data, label):
    """Match whole words within one Tesseract line, never guess among duplicates."""
    lines = {}
    for row in data.splitlines()[1:]:
        parts = row.split('\t', 11)
        if len(parts) != 12 or not normalized(parts[-1]) or parts[0] != '5':
            continue
        x,y,w,h = map(int, parts[6:10])
        lines.setdefault(tuple(parts[1:5]), []).append((normalized(parts[-1]),x,y,x+w,y+h))
    matches = []
    query = normalized(label)
    for words in lines.values():
        for i in range(len(words)):
            for count in range(1, len(query.split())+1):
                run = words[i:i+count]
                if len(run) == count and ' '.join(w[0] for w in run) == query:
                    x,y=min(w[1] for w in run),min(w[2] for w in run)
                    matches.append((x,y,max(w[3] for w in run)-x,max(w[4] for w in run)-y))
    if len(matches) != 1:
        raise ValueError(f'I need one visible match for “{label}”. Try the complete label.')
    return matches[0]


def draw_marker(box, mode, accent, dimensions=None):
    import math
    import cairo
    from gi.repository import Gdk, Gtk
    screen = Gdk.Screen.get_default()
    width, height = screen.get_width(), screen.get_height()
    x, y, w, h = box
    if dimensions:
        sx, sy = width / dimensions[0], height / dimensions[1]
        if abs(sx-sy) > 0.05:
            raise ValueError('Choose the entire desktop for accurate pointing.')
        x,y,w,h = x*sx, y*sy, w*sx, h*sy
    if not (0 <= x+w/2 < width and 0 <= y+h/2 < height):
        raise ValueError('The requested control is outside the visible desktop.')
    overlay = Gtk.Window(type=Gtk.WindowType.POPUP)
    overlay.set_accept_focus(False)
    overlay.set_app_paintable(True)
    overlay.set_visual(screen.get_rgba_visual())
    overlay.set_keep_above(True)
    overlay.set_default_size(width,height)
    overlay.move(0,0)
    color = Gdk.RGBA()
    color.parse(accent)
    start = GLib.get_monotonic_time()

    def paint(_win, cr):
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        dt = (GLib.get_monotonic_time()-start)/1e6
        if mode == 'Ping':
            cr.arc(x+w/2,y+h/2, 15+13*(dt%1),0,2*math.pi)
        else:
            cr.rectangle(x-5,y-5,w+10,h+10)
        cr.set_source_rgba(0,0,0,.80)
        cr.set_line_width(6)
        cr.stroke_preserve()
        cr.set_source_rgba(color.red,color.green,color.blue,.97)
        cr.set_line_width(3)
        cr.stroke()

    def animate(*_):
        if GLib.get_monotonic_time()-start >= 3200000:
            overlay.destroy()
            return False
        overlay.queue_draw()
        return True

    overlay.connect('draw',paint)
    overlay.realize()
    overlay.get_window().set_pass_through(True)
    overlay.show_all()
    overlay.add_tick_callback(animate)
    return overlay


if __name__ == '__main__':
    print(json.dumps(visible_labels()))
