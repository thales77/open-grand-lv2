# -*- coding: utf-8 -*-
# Open Grand LV2: Zynthian widget. A grand piano seen from above: strings, keys and pedals move as you play.
#
# The plugin packs its state into whole numbers (see updateDisplay() in open_grand.cpp):
#   strings_1..22  four strings each, 6 bits per string: level 0-31 (2 dB steps), then 32 if struck
#   keys_1..4      22 keys each, one bit per held key
#   pedals         sustain, sostenuto and soft, 7 bits each
#
# The still parts (body, brass line, fallboard) are one picture, drawn again only when the size changes.
# Everything that moves is a canvas item made once; refresh_gui() touches only what changed.

import io
import math
import time
import tkinter

from PIL import Image, ImageDraw

from zyngui import zynthian_gui_config
from zyngui import zynthian_widget_base

MULTI_INSTANCE = True

STRINGS = [f"strings_{i + 1}" for i in range(22)]
KEYS = [f"keys_{i + 1}" for i in range(4)]
PAGES = ("Sound", "Playing", "Strings")  # port groups of the plugin. Zynthian may add pages of its own
PEDALS = ("Soft", "Sost", "Sustain")
BLACK = (1, 3, 6, 8, 10)
WOUND = 24  # strings with a copper winding
DOUBLE_TAP = 0.35  # seconds
SMOOTH = 3  # the still picture is drawn this many times larger, then reduced

BRASS = "#c59a5b"
BRASS_DIM = "#5d4a30"
LACQUER = "#0b0a0a"
BOARD_FAR = "#2b1c12"  # soundboard, at the tail
BOARD_NEAR = "#120d0a"  # soundboard, at the keys
COPPER = "#7a5139"
STEEL = "#5f6166"
GOLD = "#ffe2a6"
PALE = "#a9c4e4"
GLOW = "#a8702c"
FELT = "#6d1a20"
IVORY = "#ece7dc"
EBONY = "#121112"
PRESSED = "#d9a558"
TEXT = "#efe9de"
DIM_TEXT = "#9c948a"


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def blend(a, b, t):
    """Colour between a (t=0) and b (t=1)"""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def string_colours(rest):
    """Colour of a string for each 6-bit value: ringing along (0-31), then struck (32-63)"""
    along = [blend(rest, PALE, max(0.0, (v - 12) / 19)) for v in range(32)]
    struck = [blend(rest, GOLD, min(1.0, 0.25 + v / 28)) for v in range(32)]
    return along + struck


COLOURS = (string_colours(COPPER), string_colours(STEEL))
# Light around a struck string, None when there is none
GLOWS = [None] * 32 + [blend(BOARD_NEAR, GLOW, (v - 12) / 19) if v > 14 else None for v in range(32)]


def bentside(t):
    """Outline of the piano: depth (0-1) at t, from the bass side (0) to the treble side (1)"""
    s = min(1.0, max(0.0, (t - 0.10) / 0.80))
    return 0.20 + 0.80 * (1 - s * s * (3 - 2 * s))


class zynthian_widget_open_grand(zynthian_widget_base.zynthian_widget_base):

    def __init__(self, parent):
        super().__init__(parent)
        c = self.widget_canvas = tkinter.Canvas(self, highlightthickness=0, bd=0, relief='flat',
                                                bg=zynthian_gui_config.color_bg)
        c.grid(sticky='news')
        self.ready = False
        self.picture = None
        self.drag = None  # (zctrl, x, value) while a finger moves a value
        self.last_tap = (None, 0.0)
        self.forget()

        self.still = c.create_image(0, 0, anchor='nw')
        self.glows = [c.create_rectangle(0, 0, 0, 0, width=0, state='hidden') for _ in range(88)]
        self.strings = [c.create_rectangle(0, 0, 0, 0, width=0, fill=COLOURS[k >= WOUND][0]) for k in range(88)]
        self.name = c.create_text(0, 0, fill=BRASS, text="O P E N   G R A N D")
        self.black = [(k + 21) % 12 in BLACK for k in range(88)]
        self.keys = [None] * 88
        for black in (False, True):  # black keys on top
            for k in range(88):
                if self.black[k] == black:
                    self.keys[k] = c.create_rectangle(0, 0, 0, 0, width=0, fill=EBONY if black else IVORY)
        self.pedal_fills = [c.create_rectangle(0, 0, 0, 0, width=0, fill=BRASS, state='hidden') for _ in range(3)]
        self.pedal_names = [c.create_text(0, 0, anchor='n', fill=DIM_TEXT, text=t) for t in PEDALS]
        self.tabs = []
        for i, name in enumerate(PAGES):
            tag = f"tab{i}"
            self.tabs.append((c.create_rectangle(0, 0, 0, 0, width=0, fill=zynthian_gui_config.color_bg, tags=tag),
                              c.create_rectangle(0, 0, 0, 0, width=0, fill=BRASS_DIM, tags=tag),
                              c.create_text(0, 0, fill=DIM_TEXT, text=name, tags=tag)))
            c.tag_bind(tag, '<ButtonPress-1>', lambda event, name=name: self.show_page(name))
        # The controls of the page, for the fullscreen option, which hides the knobs
        self.values = []
        for i in range(4):
            tag = f"value{i}"
            self.values.append({
                'touch': c.create_rectangle(0, 0, 0, 0, width=0, fill=zynthian_gui_config.color_bg, tags=tag),
                'name': c.create_text(0, 0, anchor='w', fill=DIM_TEXT, tags=tag),
                'value': c.create_text(0, 0, anchor='w', fill=TEXT, tags=tag),
                'track': c.create_rectangle(0, 0, 0, 0, width=0, fill=BRASS_DIM, tags=tag),
                'bar': c.create_rectangle(0, 0, 0, 0, width=0, fill=BRASS, tags=tag)})
            c.tag_bind(tag, '<ButtonPress-1>', lambda event, i=i: self.press_value(event, i))
        c.bind('<B1-Motion>', self.drag_value)
        c.bind('<ButtonRelease-1>', self.release_value)

    def forget(self):
        """Forget what is drawn, so the next refresh draws everything"""
        self.drawn_strings = [None] * 88
        self.drawn_ports = {}
        self.drawn_keys = [None] * 88
        self.drawn_pedals = [None] * 3
        self.drawn_page = None
        self.drawn_values = [None] * 4

    # --- Layout ---------------------------------------------------------------------

    def on_size(self, event):
        if not super().on_size(event):
            return False
        self.layout()
        return True

    def layout(self):
        c, w, h = self.widget_canvas, self.width, self.height
        self.ready = w >= 100 and h >= 100
        if not self.ready:
            return
        family = zynthian_gui_config.font_family
        gap = max(3, h // 70)
        small = max(9, min(18, int(min(h * 0.032, w * 0.026))))  # text heights in pixels

        # Tabs: the control pages
        tab_h = max(26, min(46, int(h * 0.105)))
        tab_w = (w - 2 * gap) / 3
        tab_font = (family, -max(9, min(int(tab_h * 0.40), int(tab_w * 0.17))))
        for i, (box, line, text) in enumerate(self.tabs):
            x0, x1 = round(gap + i * tab_w), round(gap + (i + 1) * tab_w)
            c.coords(box, x0, 0, x1, tab_h)
            c.coords(line, x0, tab_h - 2, x1, tab_h)
            c.coords(text, (x0 + x1) // 2, tab_h // 2)
            c.itemconfigure(text, font=tab_font)
        top = tab_h + 2 * gap

        # Values of the page, when the knobs are hidden
        self.fullscreen = self.knobs_hidden()
        val_h = max(28, int(h * 0.105))
        self.value_x = []
        for i, items in enumerate(self.values):
            for item in items.values():
                c.itemconfigure(item, state='normal' if self.fullscreen else 'hidden')
            x0 = round(2 * gap + i * (w - 2 * gap) / 4)
            x1 = round((i + 1) * (w - 2 * gap) / 4)
            self.value_x.append((x0, x1))
            y1 = top + val_h
            c.coords(items['touch'], x0, top - gap, x1, y1 + gap)
            c.coords(items['name'], x0, top + val_h * 0.20)
            c.coords(items['value'], x0, top + val_h * 0.62)
            c.coords(items['track'], x0, y1 - 2, x1, y1)
            c.coords(items['bar'], x0, y1 - 2, x0, y1)
            c.itemconfigure(items['name'], font=(family, -max(9, int(small * 0.85))))
            c.itemconfigure(items['value'], font=(family, -small))
        if self.fullscreen:
            top += val_h + 2 * gap

        # From the bottom: keyboard, a line of red felt, fallboard with the name, body
        left, right = gap, w - gap
        key_w = (right - left) / 52
        key_h = int(h * 0.175)
        key_y = h - gap - key_h
        fall_h = max(12, int(h * 0.058))
        base = key_y - fall_h
        c.coords(self.name, w // 2, base + (fall_h - 2) // 2)
        c.itemconfigure(self.name, font=(family, -max(7, int(fall_h * 0.46))))
        rim = max(4, h // 60)  # thickness of the case
        depth = base - top
        line = 1 if key_w >= 4 else 0
        white = 0
        for k in range(88):
            if self.black[k]:
                x = left + white * key_w
                half = key_w * 0.31
                c.coords(self.keys[k], round(x - half), key_y, round(x + half), key_y + int(key_h * 0.62))
            else:
                x = left + (white + 0.5) * key_w
                c.coords(self.keys[k], round(left + white * key_w), key_y,
                         round(left + (white + 1) * key_w) - line, h - gap)
                white += 1
            # Each string runs from its key to the bent side, moved a little to fit inside the case
            sx = left + 2 * rim + (x - left) * (1 - 4 * rim / (right - left))
            y = round(base - bentside((sx - left) / (right - left)) * depth + 3.2 * rim)
            sx = round(sx)
            thick = 2 if k < WOUND or key_w > 11 else 1
            x0 = sx - thick // 2
            c.coords(self.strings[k], x0, y, x0 + thick, base)
            c.coords(self.glows[k], x0 - 2, y, x0 + thick + 2, base)

        # Pedals, in the free corner beyond the bent side
        ped_w = max(8, int(min(h * 0.042, w * 0.032)))
        step = max(int(w * 0.105), ped_w * 2, 28)
        ped_h = int(depth * 0.27)
        self.pedal_top, self.pedal_h = top + gap, ped_h
        self.pedal_x = []
        for i in range(3):
            x = right - step * (3 - i) + step // 2
            self.pedal_x.append((x - ped_w // 2, x + ped_w // 2))
            c.coords(self.pedal_names[i], x, self.pedal_top + ped_h + gap)
            c.itemconfigure(self.pedal_names[i], font=(family, -max(9, int(small * 0.85))),
                            text=PEDALS[i] if step >= 42 else PEDALS[i][:3])

        self.draw_still(left, right, top, base, key_y, rim)
        self.forget()

    def draw_still(self, left, right, top, base, key_y, rim):
        """Draw what does not move, smoothly, as one picture"""
        s = SMOOTH
        img = Image.new("RGB", (self.width * s, self.height * s), zynthian_gui_config.color_bg)
        draw = ImageDraw.Draw(img)

        def outline(inset):
            """Case seen from above, moved inwards by inset, with rounded corners at the tail and the cheek"""
            x0, x1 = left + inset, right - inset
            points = [(x0, base)]
            for i in range(241):
                # More points near both ends, where the corners are
                x = x0 + (x1 - x0) * (1 - math.cos(math.pi * i / 240)) / 2
                y = base - bentside((x - left) / (right - left)) * (base - top) + inset * 1.15
                for edge, r in ((x - x0, 2.6 * rim), (x1 - x, 3.6 * rim)):
                    if edge < r:
                        y += r - (r * r - (r - edge) ** 2) ** 0.5
                points.append((x, y))
            points.append((x1, base))
            return [(x * s, y * s) for x, y in points]

        # Soundboard: warm at the tail, dark near the keys
        case, board = outline(0), outline(rim)
        draw.polygon(case, fill=LACQUER)
        shade = Image.new("RGB", (1, 64))
        for y in range(64):
            shade.putpixel((0, y), rgb(blend(BOARD_FAR, BOARD_NEAR, y / 63)))
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).polygon(board, fill=255)
        box = (0, top * s, img.width, base * s)
        img.paste(shade.resize((img.width, box[3] - box[1]), Image.BILINEAR), box[:2], mask.crop(box))
        draw.line(board, fill=BRASS_DIM, width=s, joint="curve")
        # Bridge: the line the strings rest on
        bridge = [(x, y + (base * s - y) * 0.16) for x, y in outline(2 * rim)[36:-36]]
        draw.line(bridge, fill=blend(BRASS_DIM, BOARD_FAR, 0.35), width=2 * s, joint="curve")
        draw.line(case, fill=BRASS, width=2 * s, joint="curve")

        # Fallboard and felt
        draw.rectangle((left * s, base * s, right * s, key_y * s), fill=LACQUER)
        draw.rectangle((left * s, base * s, right * s, base * s + s - 1), fill=BRASS)
        draw.rectangle((left * s, (key_y - 3) * s, right * s, key_y * s), fill=FELT)

        # Pedals at rest
        for x0, x1 in self.pedal_x:
            draw.rounded_rectangle(((x0 - 3) * s, (self.pedal_top - 3) * s, (x1 + 3) * s,
                                    (self.pedal_top + self.pedal_h + 3) * s),
                                   radius=5 * s, fill=LACQUER, outline=BRASS_DIM, width=s)

        data = io.BytesIO()
        img.resize((self.width, self.height), Image.BOX).save(data, "PNG", compress_level=1)
        self.picture = tkinter.PhotoImage(data=data.getvalue(), format="png")  # keep a reference: Tk does not
        self.widget_canvas.itemconfigure(self.still, image=self.picture)

    def knobs_hidden(self):
        return not getattr(self.zyngui_control, "sidebar_shown", True)

    # --- Drawing --------------------------------------------------------------------

    def set_processor(self, processor):
        super().set_processor(processor)
        self.drag = None
        self.forget()

    def get_pages(self):
        pages = self.processor.get_ctrl_screens()
        return pages if isinstance(pages, dict) else {}

    def get_controls(self):
        """Controls of the page that the knobs drive"""
        page = getattr(self.processor, "current_screen_index", 0)
        screens = list(self.get_pages().values())
        return screens[page] if isinstance(page, int) and 0 <= page < len(screens) else []

    def port(self, symbol):
        """New value of an output port, or None if it is what is already drawn"""
        try:
            value = int(self.monitors[symbol])
        except (KeyError, TypeError, ValueError):
            return None
        if self.drawn_ports.get(symbol) == value:
            return None
        self.drawn_ports[symbol] = value
        return value

    def refresh_gui(self):
        if not self.ready or self.processor is None:
            return
        if self.fullscreen != self.knobs_hidden():
            self.layout()
        for port, symbol in enumerate(STRINGS):
            bits = self.port(symbol)
            if bits is not None:
                for k in range(port * 4, port * 4 + 4):
                    self.draw_string(k, bits & 63)
                    bits >>= 6
        c = self.widget_canvas
        for port, symbol in enumerate(KEYS):
            bits = self.port(symbol)
            if bits is None:
                continue
            for k in range(port * 22, port * 22 + 22):
                held = bits & 1
                bits >>= 1
                if held != self.drawn_keys[k]:
                    self.drawn_keys[k] = held
                    c.itemconfigure(self.keys[k], fill=PRESSED if held else EBONY if self.black[k] else IVORY)
        bits = self.port("pedals")
        if bits is not None:
            for i, shift in enumerate((14, 7, 0)):  # drawn as on a piano: soft, sostenuto, sustain
                self.draw_pedal(i, bits >> shift & 127)
        self.refresh_page()

    def draw_string(self, k, value):
        old = self.drawn_strings[k]
        if value == old:
            return
        self.drawn_strings[k] = value
        c, colours = self.widget_canvas, COLOURS[k >= WOUND]
        if old is None or colours[value] != colours[old]:
            c.itemconfigure(self.strings[k], fill=colours[value])
        if old is None or GLOWS[value] != GLOWS[old]:
            if GLOWS[value]:
                c.itemconfigure(self.glows[k], fill=GLOWS[value], state='normal')
            else:
                c.itemconfigure(self.glows[k], state='hidden')

    def draw_pedal(self, i, value):
        if value == self.drawn_pedals[i]:
            return
        self.drawn_pedals[i] = value
        c = self.widget_canvas
        x0, x1 = self.pedal_x[i]
        c.coords(self.pedal_fills[i], x0, self.pedal_top, x1, self.pedal_top + self.pedal_h * value // 127)
        c.itemconfigure(self.pedal_fills[i], state='normal' if value else 'hidden')
        c.itemconfigure(self.pedal_names[i], fill=BRASS if value else DIM_TEXT)

    def refresh_page(self):
        c = self.widget_canvas
        page = getattr(self.processor, "current_screen_index", 0)
        if page != self.drawn_page:
            self.drawn_page = page
            self.drawn_values = [None] * 4
            names = list(self.get_pages())
            current = names[page] if isinstance(page, int) and 0 <= page < len(names) else None
            for name, (box, line, text) in zip(PAGES, self.tabs):
                on = name == current
                c.itemconfigure(line, fill=BRASS if on else BRASS_DIM)
                c.itemconfigure(text, fill=TEXT if on else DIM_TEXT)
        if not self.fullscreen:
            return
        controls = self.get_controls()
        for i, items in enumerate(self.values):
            zctrl = controls[i] if i < len(controls) else None
            drawn = (zctrl.name, zctrl.value) if zctrl else ()
            if drawn == self.drawn_values[i]:
                continue
            self.drawn_values[i] = drawn
            x0, x1 = self.value_x[i]
            part = 0.0
            if zctrl and zctrl.value_max > zctrl.value_min:
                part = min(1.0, max(0.0, (zctrl.value - zctrl.value_min) / (zctrl.value_max - zctrl.value_min)))
            _, y0, _, y1 = c.coords(items['track'])
            c.coords(items['bar'], x0, y0, round(x0 + part * (x1 - x0)), y1)
            c.itemconfigure(items['track'], state='normal' if zctrl else 'hidden')
            c.itemconfigure(items['bar'], state='normal' if part else 'hidden')
            c.itemconfigure(items['name'], text=zctrl.name if zctrl else "")
            c.itemconfigure(items['value'], text=self.value_text(zctrl) if zctrl else "")

    @staticmethod
    def value_text(zctrl):
        if zctrl.labels:
            return str(zctrl.get_value2label())
        unit = {"gain": " dB", "tuning": " Hz", "tone": ""}.get(zctrl.symbol, " %")
        digits = {"gain": 1, "tuning": 1, "tone": 2}.get(zctrl.symbol, 0)
        return f"{zctrl.value:.{digits}f}{unit}"

    # --- Touch ----------------------------------------------------------------------

    def show_page(self, name):
        """Select a control page of this processor, so the knobs drive it"""
        names = list(self.get_pages())
        if name not in names:
            return
        index = names.index(name)
        ctrl = self.zyngui_control
        for i, data in enumerate(ctrl.list_data):
            if len(data) >= 5 and data[1] is not None and data[1] >= 0 \
                    and data[3] is self.processor and data[4] == index:
                ctrl.select(i)
                return

    def press_value(self, event, i):
        """Take a value to drag it. A double tap sets its default"""
        controls = self.get_controls()
        if i >= len(controls):
            return
        zctrl, now = controls[i], time.monotonic()
        if self.last_tap[0] is zctrl and now - self.last_tap[1] < DOUBLE_TAP:
            self.last_tap = (None, 0.0)
            zctrl.set_value(zctrl.value_default, True)
            return
        self.last_tap = (zctrl, now)
        self.drag = (zctrl, event.x, zctrl.value)

    def drag_value(self, event):
        if self.drag is None:
            return
        zctrl, x, value = self.drag
        span = zctrl.value_max - zctrl.value_min
        value += (event.x - x) * span / max(1, self.width // 4)
        value = min(zctrl.value_max, max(zctrl.value_min, value))
        zctrl.set_value(round(value) if zctrl.labels else value, True)

    def release_value(self, event):
        self.drag = None
