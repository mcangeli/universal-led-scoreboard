"""Experimental keyless ESPN classification fallback.

Only explicit competition status and published orders are used. ESPN's
undocumented live behavior still requires a real race-weekend validation.
"""
from datetime import datetime
from .f1_data import DriverRow, RacePage, UTC, number, timestamp

ESPN_F1 = 'https://site.api.espn.com/apis/site/v2/sports/racing/f1/scoreboard'

# Observed ESPN session abbreviations. Unknown types never match by time alone.
SESSION_TYPES = {
    'RACE': {'RACE'}, 'QUALIFYING': {'QUAL'},
    'FP1': {'FP1'}, 'FP2': {'FP2'}, 'FP3': {'FP3'},
    'SPRINT': {'SR'}, 'SPRINT QUAL': {'SS'},
}


class ESPNF1:
    def __init__(self, fetch):
        self.fetch = fetch

    def refresh(self, session, *, include_map=False):
        day = datetime.fromtimestamp(session.starts, UTC).strftime('%Y%m%d')
        payload = self.fetch(ESPN_F1 + '?dates=' + day)
        return espn_page(payload, session), None


def espn_page(payload, session):
    """Match the individual session, not the encompassing Grand Prix event."""
    allowed = SESSION_TYPES.get(session.label.upper(), set())
    choices = []
    for event in payload['events']:
        for comp in event.get('competitions', []):
            label = str(comp.get('type', {}).get('abbreviation', '')).upper()
            start = timestamp(comp.get('startDate') or comp.get('date'))
            if label in allowed and start is not None and abs(start-session.starts) <= 1800:
                choices.append((abs(start-session.starts), comp))
    if len(choices) != 1:
        return None
    comp = choices[0][1]
    state = comp.get('status', {}).get('type', {})
    if state.get('state') == 'in' and state.get('completed') is False:
        status = 'live'
    elif state.get('state') == 'post' and state.get('completed') is True and state.get('name') == 'STATUS_FINAL':
        status = 'final'
    else:
        return None

    rows = []
    seen = set()
    for competitor in comp.get('competitors', []):
        if not isinstance(competitor, dict):
            return None
        athlete = competitor.get('athlete') or {}
        name = athlete.get('shortName') or athlete.get('displayName') or athlete.get('fullName')
        pos = number(competitor.get('order'))
        if not isinstance(name, str) or not name.strip() or pos < 1 or pos > 40 or pos in seen:
            return None
        seen.add(pos)
        # ESPN's scoreboard supplies names, but not always driver codes,
        # team colors, gaps, tires or telemetry. Do not invent those fields.
        code = athlete.get('abbreviation') or name.split()[-1]
        if not isinstance(code, str) or not code.strip():
            return None
        rows.append(DriverRow(pos, code.strip().upper()[:6], ''))
    if len(rows) < 2 or seen != set(range(1, len(rows)+1)):
        return None
    rows.sort(key=lambda row: row.position)
    return RacePage(session.key, status, session.event,
                    'ESPN F1 LIVE' if status == 'live' else 'ESPN F1 FINAL',
                    tuple(rows), source='ESPN')
