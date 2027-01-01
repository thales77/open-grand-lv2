"""Fixture for widget_check.py of the zynthian-lv2-plugin skill (zynthian-ui/.claude/skills): control pages
like Zynthian's, one per port group, and a page selector.

    python3 <skill>/scripts/widget_check.py zyngui/zynthian_widget_open_grand.py --fixture test/widget_fixture.py
"""


def pages_of(proc):
    pages = {}
    for zctrl in proc.controllers_dict.values():
        pages.setdefault(zctrl.group_name, []).append(zctrl)
    return pages


def setup(h):
    h.add_processor(2)
    for proc in h.processors:
        pages = pages_of(proc)
        proc.get_ctrl_screens = lambda pages=pages: pages
        proc.zctrl_screens = list(pages.values())
    proc = h.processor
    h.view.list_data = [(None, i, name, proc, i) for i, name in enumerate(pages_of(proc))]

    # The knobs are hidden at the fullscreen sizes, as wide as the screen
    class View(type(h.view)):
        @property
        def sidebar_shown(self):
            return h.widget is None or h.widget.width not in (320, 480, 800, 1280)
    h.view = View(**vars(h.view))

    def select(i):
        h.log.append(("select", (i,), {}))
        h.processor.current_screen_index = i
    h.view.select = select


def checks(h):
    names = list(pages_of(h.processor))
    if names != ["Sound", "Playing", "Strings"]:
        h.fail(f"control pages {names}")
    for i in (2, 1, 0):
        h.widget.show_page(names[i])
        if h.log[-1][:2] != ("select", (i,)):
            h.fail(f"the {names[i]} tab does not select page {i}")
