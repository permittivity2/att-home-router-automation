#!/usr/bin/env python3
"""Unit tests for the Firewall Advanced / Reflexive ACL check (post-cutover #112).

Self-contained: a synthetic dosprotect.ha page plus a fake gateway and config,
so it runs with no live gateway (unlike test_core.py). Run: python3 test_firewall_advanced.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'usr/local/lib/python3.11/site-packages'))

from att_gateway.checks import ConfigurationChecker
from att_gateway.handlers.v6_34 import FirmwareHandler_6_34


def _sel(name, off_selected, on_selected):
    return (f'<select name="{name}">'
            f'<option value="off"{" selected" if off_selected else ""}>Off</option>'
            f'<option value="on"{" selected" if on_selected else ""}>On</option></select>')


def page(reflexive='off'):
    """A dosprotect.ha page with the real field names (echo-to-LAN off, the two
    device-address drops on, reflexive as given, ALG ESP off / SIP on)."""
    return ('<html><body><form action="/cgi-bin/dosprotect.ha" method="post">'
            '<input type="hidden" name="nonce" value="NONCE123"/>'
            + _sel('downstream_echo_rqst_drop', True, False)
            + _sel('downstream_echo_rqst_drop_lan', False, True)
            + _sel('icmp_downstream_echo_rqst_drop_wan', False, True)
            + _sel('reflexive', reflexive == 'off', reflexive == 'on')
            + _sel('algesp', True, False)
            + _sel('algsip', False, True)
            + '<input type="submit" name="Save" value="Save"/></form></body></html>')


fails = 0


def check(cond, msg):
    global fails
    print(('ok   ' if cond else 'FAIL ') + msg)
    if not cond:
        fails += 1


# --- handler: parse + build ------------------------------------------------
h = FirmwareHandler_6_34()
parsed = h.parse_firewall_advanced_page(page('off'))
check(parsed['reflexive_acl'] == 'off', 'parse: reflexive = off')
check(parsed['downstream_echo_rqst_drop_lan'] == 'on', 'parse: sibling drop_lan = on preserved')
check(parsed['algsip'] == 'on', 'parse: sibling algsip = on preserved')

form = h.build_firewall_advanced_form_data(page('on'), reflexive_acl='off')
check(form['nonce'] == 'NONCE123', 'build: nonce carried through')
check(form['reflexive'] == 'off', 'build: reflexive changed to off')
check(form['downstream_echo_rqst_drop'] == 'off'
      and form['downstream_echo_rqst_drop_lan'] == 'on'
      and form['icmp_downstream_echo_rqst_drop_wan'] == 'on'
      and form['algesp'] == 'off' and form['algsip'] == 'on',
      'build: every sibling re-submitted unchanged')
check(form['Save'] == 'Save', 'build: Save button present')

form_noop = h.build_firewall_advanced_form_data(page('off'))
check(form_noop['reflexive'] == 'off', 'build: with no change arg, reflexive kept as read')


# --- the check, with a fake gateway + config -------------------------------
class FakeGateway:
    def __init__(self, reflexive):
        self.state = reflexive
        self.updates = []
        self.firmware_version = '6.38.5'

    def get_firewall_advanced(self):
        return {'reflexive_acl': self.state}

    def update_firewall_advanced(self, reflexive_acl=None):
        self.updates.append(reflexive_acl)
        self.state = reflexive_acl
        return True


class FakeConfig:
    def __init__(self, expected='off', auto_fix=True, enabled=True):
        self._e, self._af, self._on = expected, auto_fix, enabled

    def is_auto_fix_enabled(self):
        return self._af

    def get_expected_firewall_advanced(self):
        return {'reflexive_acl': self._e} if self._on else None


# already off -> ok, no fix
g = FakeGateway('off'); c = ConfigurationChecker(g, FakeConfig())
check(c.check_firewall_advanced() is True and not c.fixes_applied and not g.updates,
      'check: already off -> ok, nothing changed')

# on -> detected, fixed to off, verified
g = FakeGateway('on'); c = ConfigurationChecker(g, FakeConfig())
r = c.check_firewall_advanced()
check(r is True and g.state == 'off' and g.updates == ['off'] and c.fixes_applied,
      'check: on -> fixed to off and verified')
check(len(c.issues_found) == 1, 'check: the mismatch recorded as an issue')

# on + auto_fix disabled -> flagged, not changed
g = FakeGateway('on'); c = ConfigurationChecker(g, FakeConfig(auto_fix=False))
check(c.check_firewall_advanced() is False and not g.updates and c.issues_found,
      'check: on + auto_fix off -> flagged, gateway untouched')

# section disabled -> pass (no-op)
g = FakeGateway('on'); c = ConfigurationChecker(g, FakeConfig(enabled=False))
check(c.check_firewall_advanced() is True and not g.updates,
      'check: section disabled -> pass, nothing read or changed')

print('RESULT:', 'all passed' if fails == 0 else f'{fails} FAILED')
sys.exit(1 if fails else 0)
