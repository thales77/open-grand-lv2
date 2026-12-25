# -*- coding: utf-8 -*-
# Open Grand LV2: Zynthian widget. Shows the strings, keys and pedals of the piano.
#
# The plugin packs its state into whole numbers (see updateDisplay() in open_grand.cpp):
#   strings_1..22  four strings each, 6 bits per string: level 0-31 (2 dB steps), then 32 if struck
#   keys_1..4      22 keys each, one bit per held key
#   pedals         sustain, sostenuto and soft, 7 bits each

import tkinter

from zyngui import zynthian_gui_config
from zyngui import zynthian_widget_base

MULTI_INSTANCE = True

STRINGS = [f"strings_{i + 1}" for i in range(22)]
KEYS = [f"keys_{i + 1}" for i in range(4)]
PAGES = ("Sound", "Playing", "Setup")  # Zynthian may add its own, such as "MIDI Controllers"
BLACK = (1, 3, 6, 8, 10)
WOUND = 24  # strings with a copper winding

BG = "#0d0f12"
FELT = "#7d1f24"
COPPER = "#6b4835"
STEEL = "#4a525d"
GOLD = "#ffc766"
BLUE = "#8fc3ff"
WHITE_KEY = "#e9e7e1"
BLACK_KEY = "#15171a"
PRESSED = "#e09a3a"
PEDAL = "#2a323d"
ACCENT = "#e3b25c"
DIM_TEXT = "#a4adb8"
TAB = "#1a1e24"


def blend(a, b, t):
    """Colour between a (t=0) and b (t=1)"""
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def string_colours(rest):
    """Colour of a string for each 6-bit value: ringing along (0-31), then struck (32-63)"""
    along = [blend(rest, BLUE, max(0.0, (v - 12) / 19)) for v in range(32)]
    struck = [blend(rest, GOLD, min(1.0, 0.2 + v / 28)) for v in range(32)]
    return along + struck


COLOURS = (string_colours(COPPER), string_colours(STEEL))
GLOW = [BG] * 32 + [blend(BG, "#ffa030", max(0.0, (v - 14) / 34)) for v in range(32)]


class zynthian_widget_open_grand(zynthian_widget_base.zynthian_widget_base):

    def __init__(self, parent):
        super().__init__(parent)
        self.widget_canvas = tkinter.Canvas(self, highlightthickness=0, bd=0, relief='flat', bg=BG)
        self.widget_canvas.grid(sticky='news')
        self.ready = False
        self.forget()

        c = self.widget_canvas
        self.glows = [c.create_rectangle(0, 0, 0, 0, width=0, fill=BG) for _ in range(88)]
        self.strings = [c.create_rectangle(0, 0, 0, 0, width=0, fill=COLOURS[k >= WOUND][0]) for k in range(88)]
        self.felt = c.create_rectangle(0, 0, 0, 0, width=0, fill=FELT)
        self.black = [(k + 21) % 12 in BLACK for k in range(88)]
        self.keys = [None] * 88
        for black in (False, True):  # black keys on top
            for k in range(88):
                if self.black[k] == black:
                    self.keys[k] = c.create_rectangle(0, 0, 0, 0, width=0, fill=BLACK_KEY if black else WHITE_KEY)
        self.pedal_boxes = [c.create_rectangle(0, 0, 0, 0, width=0, fill=PEDAL) for _ in range(3)]
        self.pedal_fills = [c.create_rectangle(0, 0, 0, 0, width=0, fill=ACCENT) for _ in range(3)]
        self.pedal_names = [c.create_text(0, 0, anchor='n', fill=DIM_TEXT, text=t) for t in ("Soft", "Sost", "Sustain")]
        self.tabs = []
        for i in range(3):
            tag = f"tab{i}"
            self.tabs.append((c.create_rectangle(0, 0, 0, 0, width=0, fill=TAB, tags=tag),
                              c.create_rectangle(0, 0, 0, 0, width=0, fill=TAB, tags=tag),
                              c.create_text(0, 0, fill=DIM_TEXT, text=PAGES[i], tags=tag)))
            c.tag_bind(tag, '<ButtonPress-1>', lambda event, name=PAGES[i]: self.show_page(name))
        # The controls of the page, for the fullscreen option, which hides the knobs
        self.values = [c.create_text(0, 0, anchor='w', fill=DIM_TEXT, state='hidden') for _ in range(4)]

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
        gap = max(2, h // 90)
        tab_h = max(24, min(46, int(h * 0.11)))
        small = -max(9, min(20, int(h * 0.034)))  # negative sizes are pixels

        for i, (box, line, text) in enumerate(self.tabs):
            x0 = gap + i * (w - gap) // 3
            x1 = (i + 1) * (w - gap) // 3
            c.coords(box, x0, gap, x1, gap + tab_h)
            c.coords(line, x0, gap + tab_h - 3, x1, gap + tab_h)
            c.coords(text, (x0 + x1) // 2, gap + tab_h // 2 - 1)
            c.itemconfigure(text, font=(family, -max(10, int(tab_h * 0.4))))

        top = tab_h + 2 * gap
        fullscreen = self.knobs_hidden()
        for i, item in enumerate(self.values):
            c.coords(item, gap + i * w // 4, top + gap + int(h * 0.04))
            c.itemconfigure(item, font=(family, small), state='normal' if fullscreen else 'hidden')
        if fullscreen:
            top += gap + int(h * 0.09)

        # Keyboard: 52 white keys across the width
        key_w = (w - 2 * gap) / 52
        key_h = int(h * 0.205)
        key_y = h - gap - key_h
        line = 1 if key_w >= 4 else 0
        felt_h = max(3, h // 72)
        base = key_y - felt_h - 1
        c.coords(self.felt, gap, base, w - gap, base + felt_h)
        longest = base - top - gap
        white = 0
        for k in range(88):
            if self.black[k]:
                x = gap + white * key_w
                half = key_w * 0.33
                c.coords(self.keys[k], round(x - half), key_y, round(x + half), key_y + int(key_h * 0.63))
            else:
                x = gap + (white + 0.5) * key_w
                c.coords(self.keys[k], round(gap + white * key_w), key_y,
                         round(gap + (white + 1) * key_w) - line, h - gap)
                white += 1
            # Strings get shorter towards the treble, like in a grand
            y = base - int(longest * (0.16 + 0.84 * (1 - k / 87) ** 1.55))
            x = round(x)
            thick = 2 if k < WOUND or key_w > 11 else 1
            c.coords(self.strings[k], x - thick // 2, y, x - thick // 2 + thick, base)
            c.coords(self.glows[k], x - thick // 2 - 2, y, x - thick // 2 + thick + 2, base)

        # Pedals, in the free corner above the short strings
        box_w, step = max(8, int(h * 0.065)), int(max(h * 0.165, w * 0.09))
        self.pedal_top, self.pedal_h = top + 2 * gap, int(h * 0.13)
        self.pedal_x = []
        for i in range(3):
            x = w - gap - step * (3 - i) + step // 2
            self.pedal_x.append((x - box_w // 2, x + box_w // 2))
            c.coords(self.pedal_boxes[i], x - box_w // 2, self.pedal_top, x + box_w // 2, self.pedal_top + self.pedal_h)
            c.coords(self.pedal_names[i], x, self.pedal_top + self.pedal_h + gap)
            c.itemconfigure(self.pedal_names[i], font=(family, small))
        self.forget()

    def knobs_hidden(self):
        return not getattr(self.zyngui_control, "sidebar_shown", True)

    # --- Drawing --------------------------------------------------------------------

    def set_processor(self, processor):
        super().set_processor(processor)
        self.forget()

    def get_pages(self):
        pages = self.processor.get_ctrl_screens()
        return pages if isinstance(pages, dict) else {}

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
        c = self.widget_canvas
        for port, symbol in enumerate(STRINGS):
            bits = self.port(symbol)
            if bits is None:
                continue
            for k in range(port * 4, port * 4 + 4):
                value = bits & 63
                bits >>= 6
                old = self.drawn_strings[k]
                if value != old:
                    self.drawn_strings[k] = value
                    colours = COLOURS[k >= WOUND]
                    if old is None or colours[value] != colours[old]:
                        c.itemconfigure(self.strings[k], fill=colours[value])
                    if old is None or GLOW[value] != GLOW[old]:
                        c.itemconfigure(self.glows[k], fill=GLOW[value])
        for port, symbol in enumerate(KEYS):
            bits = self.port(symbol)
            if bits is None:
                continue
            for k in range(port * 22, port * 22 + 22):
                held = bits & 1
                bits >>= 1
                if held != self.drawn_keys[k]:
                    self.drawn_keys[k] = held
                    c.itemconfigure(self.keys[k], fill=PRESSED if held else BLACK_KEY if self.black[k] else WHITE_KEY)
        bits = self.port("pedals")
        if bits is not None:
            for i, shift in enumerate((14, 7, 0)):  # drawn as on a piano: soft, sostenuto, sustain
                value = bits >> shift & 127
                if value != self.drawn_pedals[i]:
                    self.drawn_pedals[i] = value
                    x0, x1 = self.pedal_x[i]
                    c.coords(self.pedal_fills[i], x0, self.pedal_top, x1, self.pedal_top + self.pedal_h * value // 127)
                    c.itemconfigure(self.pedal_fills[i], fill=ACCENT if value else PEDAL)
                    c.itemconfigure(self.pedal_names[i], fill=ACCENT if value else DIM_TEXT)
        self.refresh_page()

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
                c.itemconfigure(box, fill=zynthian_gui_config.color_panel_bg if on else TAB)
                c.itemconfigure(line, fill=ACCENT if on else TAB)
                c.itemconfigure(text, fill=zynthian_gui_config.color_panel_tx if on else DIM_TEXT)
        if not self.knobs_hidden():
            return
        screens = list(self.get_pages().values())
        controls = screens[page] if isinstance(page, int) and 0 <= page < len(screens) else []
        for i in range(4):
            text = ""
            if i < len(controls):
                zctrl = controls[i]
                label = zctrl.get_value2label() if zctrl.labels else f"{zctrl.value:.4g}"
                text = f"{zctrl.name}\n{label}"
            if text != self.drawn_values[i]:
                self.drawn_values[i] = text
                c.itemconfigure(self.values[i], text=text)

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
