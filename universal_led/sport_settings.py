"""Validated, versioned native settings for scoreboard sports and rotation."""
from __future__ import annotations
import json
from pathlib import Path
from .config_store import save_config
from .fair_rotation import DEFAULT_MAXIMUM_WAIT, validate_maximum_wait

from .college_football_teams import FBS_TEAM_IDS
from .f1_runtime import DEFAULT_F1
from .nascar_runtime import DEFAULT_NASCAR

SPORTS=('mlb','nba','wnba','nfl','cfb','nhl','mls','nwsl','efl','english','f1','nascar')
DEFAULT_SETTINGS={
    'version':1,
    'maximum_content_wait_seconds': DEFAULT_MAXIMUM_WAIT,
    'active_sport':'mlb',
    'sports':{name:{'enabled':name=='mlb','news_enabled':name=='mlb'} for name in SPORTS},
    'mlb':{'favorite_teams':['ATL'],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12,
           'live_classic_percent':50,'live_matchup_percent':25},
    'nhl':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12},
    'nba':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12},
    'wnba':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12},
    'nfl':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12},
    'cfb':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12},
    'mls':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12,'provider':'league_first'},
    'nwsl':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12,'provider':'league_first'},
    'english':{'favorite_teams':[],'mode':'fallback','refresh_seconds':60,'rotation_seconds':12,
               'enabled_leagues':['EPL','CHAMPIONSHIP','LEAGUE_ONE','LEAGUE_TWO']},
    'f1':dict(DEFAULT_F1),
    'nascar':dict(DEFAULT_NASCAR),
    'news':{'rotation_interval':5,'headline_seconds':12,'scroll_chars_per_second':3,'headline_mode':'paged'},
    'scoring_alerts':{'enabled':False,'scope':'favorites','seconds':8},
    'standings':{'enabled':False,'page_seconds':12,'refresh_seconds':900},
    'game_interruptions':{'delayed':'when_no_live','postponed':'when_no_live',
                          'rescheduled':'when_no_live','suspended':'when_no_live'}
}

def validate_settings(value):
    if not isinstance(value,dict) or not (set(DEFAULT_SETTINGS)-{'maximum_content_wait_seconds','news','nhl','nba','wnba','nfl','cfb','mls','nwsl','english','f1','nascar','scoring_alerts','game_interruptions','standings'} <= set(value) <= set(DEFAULT_SETTINGS)):
        raise ValueError('Settings require version, active_sport, sports and mlb')
    value=dict(value,game_interruptions=dict(DEFAULT_SETTINGS['game_interruptions']) | value.get('game_interruptions',{}),
               scoring_alerts=dict(DEFAULT_SETTINGS['scoring_alerts']) | value.get('scoring_alerts',{}),
               standings=dict(DEFAULT_SETTINGS['standings']) | value.get('standings',{}),
               news=dict(DEFAULT_SETTINGS['news']) | value.get('news',{}),
               nhl=dict(DEFAULT_SETTINGS['nhl']) | value.get('nhl',{}),
               nba=dict(DEFAULT_SETTINGS['nba']) | value.get('nba',{}),
               wnba=dict(DEFAULT_SETTINGS['wnba']) | value.get('wnba',{}),
               nfl=dict(DEFAULT_SETTINGS['nfl']) | value.get('nfl',{}),
               cfb=dict(DEFAULT_SETTINGS['cfb']) | value.get('cfb',{}),
               mls=dict(DEFAULT_SETTINGS['mls']) | value.get('mls',{}),
               nwsl=dict(DEFAULT_SETTINGS['nwsl']) | value.get('nwsl',{}),
               english=dict(DEFAULT_SETTINGS['english']) | value.get('english',{}),
               f1=dict(DEFAULT_F1) | value.get('f1',{}),
               nascar=dict(DEFAULT_NASCAR) | value.get('nascar',{}))
    value['maximum_content_wait_seconds'] = validate_maximum_wait(
        value.get('maximum_content_wait_seconds', DEFAULT_MAXIMUM_WAIT))
    standings=value['standings']
    optional_standings = {'leagues', 'mlb_divisions', 'nhl_divisions', 'nhl_wild_cards', 'nba_conferences', 'nfl_divisions', 'mls_conferences', 'nwsl', 'wnba'}
    if (not set(DEFAULT_SETTINGS['standings']) <= set(standings)
            or set(standings) - set(DEFAULT_SETTINGS['standings']) - optional_standings
            or type(standings['enabled']) is not bool):
        raise ValueError('Invalid standings settings')
    if 'leagues' in standings:
        from .english_football import COMPETITIONS
        leagues = standings['leagues']
        if (not isinstance(leagues, list) or len(leagues) != len(set(leagues)) or
                any(not isinstance(name, str) or name not in COMPETITIONS for name in leagues)):
            raise ValueError('Invalid standings league selection')
    if 'mlb_divisions' in standings:
        from .mlb_standings_feed import DIVISION_KEYS
        divisions = standings['mlb_divisions']
        if (not isinstance(divisions, list) or len(divisions) != len(set(divisions)) or
                any(not isinstance(name, str) or name not in DIVISION_KEYS.values()
                    for name in divisions)):
            raise ValueError('Invalid MLB standings division selection')
    if 'nhl_divisions' in standings:
        from .nhl_standings_feed import NHL_DIVISIONS
        divisions = standings['nhl_divisions']
        if (not isinstance(divisions, list) or len(divisions) != len(set(divisions)) or
                any(not isinstance(name, str) or name not in NHL_DIVISIONS
                    for name in divisions)):
            raise ValueError('Invalid NHL standings division selection')
    if 'nhl_wild_cards' in standings:
        from .nhl_standings_feed import NHL_WILD_CARD_GROUPS
        groups = standings['nhl_wild_cards']
        if (not isinstance(groups, list) or len(groups) != len(set(groups)) or
                any(not isinstance(name, str) or name not in NHL_WILD_CARD_GROUPS
                    for name in groups)):
            raise ValueError('Invalid NHL wild card selection')
    if 'nba_conferences' in standings:
        from .nba_standings_feed import NBA_CONFERENCES
        groups = standings['nba_conferences']
        if (not isinstance(groups, list) or any(type(name) is not str or name not in NBA_CONFERENCES for name in groups)
                or len(groups) != len(set(groups))):
            raise ValueError('Invalid NBA conference selection')
    if 'nfl_divisions' in standings:
        from .nfl_standings_feed import NFL_DIVISIONS
        groups = standings['nfl_divisions']
        if (not isinstance(groups, list) or len(groups) != len(set(groups)) or
                any(type(name) is not str or name not in NFL_DIVISIONS for name in groups)):
            raise ValueError('Invalid NFL standings division selection')
    if any(type(standings[key]) is not bool for key in ('nwsl', 'wnba') if key in standings):
        raise ValueError('Invalid single-table standings selection')
    if 'mls_conferences' in standings:
        from .mls_standings_feed import MLS_CONFERENCES
        groups = standings['mls_conferences']
        if (not isinstance(groups, list) or len(groups) != len(set(groups)) or
                any(type(name) is not str or name not in MLS_CONFERENCES for name in groups)):
            raise ValueError('Invalid MLS conference selection')
    for key,low,high in (('page_seconds',3,3600),('refresh_seconds',60,86400)):
        number=standings[key]
        if type(number) not in (int,float) or not low<=number<=high:
            raise ValueError('Invalid standings '+key)
    interruption_options=value['game_interruptions']
    if set(interruption_options)!=set(DEFAULT_SETTINGS['game_interruptions']):
        raise ValueError('Invalid game interruption settings')
    from .game_interruptions import InterruptionPolicy
    InterruptionPolicy(**interruption_options)
    alert_options=value['scoring_alerts']
    if set(alert_options)!=set(DEFAULT_SETTINGS['scoring_alerts']):
        raise ValueError('Invalid scoring alert settings')
    from .scoring_alerts import ScoringAlerts
    ScoringAlerts(**alert_options)
    if set(value['news'])!=set(DEFAULT_SETTINGS['news']):
        raise ValueError('Invalid news rotation settings')
    if value['news']['headline_mode'] not in ('paged', 'horizontal'):
        raise ValueError('Invalid headline display mode')
    for key,minimum,maximum in (('rotation_interval',1,20),('headline_seconds',3,120),('scroll_chars_per_second',1,15)):
        number=value['news'][key]
        if type(number) is not int or not minimum<=number<=maximum:
            raise ValueError('Invalid news setting: '+key)
    if type(value['version']) is not int or value['version']!=1:
        raise ValueError('Unsupported settings version')
    if value['active_sport'] not in SPORTS:
        raise ValueError('Unknown active sport')
    sports=value['sports']
    if isinstance(sports,dict):
        sports=dict(sports)
        for name in SPORTS:
            sports.setdefault(name, dict(DEFAULT_SETTINGS['sports'][name]))
    if not isinstance(sports,dict) or set(sports)!=set(SPORTS):
        raise ValueError('Invalid sports list')
    sports={name:dict(entry) if isinstance(entry,dict) else entry for name,entry in sports.items()}
    for name,entry in sports.items():
        if not isinstance(entry,dict) or set(entry) not in ({'enabled'},{'enabled','news_enabled'}) or type(entry['enabled']) is not bool:
            raise ValueError('Invalid sport enabled flag: '+name)
        entry.setdefault('news_enabled',name=='mlb')
        if type(entry['news_enabled']) is not bool:
            raise ValueError('Invalid sport news flag: '+name)
    value=dict(value,sports=sports)
    if not sports[value['active_sport']]['enabled']:
        raise ValueError('Active sport must be enabled')
    if value['active_sport'] not in ('mlb','nhl','nba','wnba','nfl','cfb','mls','nwsl','english','f1','nascar'):
        raise ValueError('This sport is not supported by the current rendering engine')
    f1=value['f1']
    if set(f1)!=set(DEFAULT_F1):
        raise ValueError('Invalid F1 settings')
    for key in ('exclusive','show_results','show_standings','show_countdown','show_circuit','show_live_map','alerts','replay','espn_fallback'):
        if type(f1[key]) is not bool:
            raise ValueError('Invalid F1 '+key)
    for key,low,high in (('rotation_seconds',5,3600),('refresh_seconds',60,3600),('broadcast_delay',0,120)):
        if type(f1[key]) is not int or not low<=f1[key]<=high:
            raise ValueError('Invalid F1 '+key)
    sessions=f1['live_sessions']
    if not isinstance(sessions,list) or any(x not in ('practice','qualifying','sprint','race') for x in sessions) or len(sessions)!=len(set(sessions)):
        raise ValueError('Invalid F1 session selection')
    favorites=f1['favorite_teams']
    if not isinstance(favorites,list) or any(not isinstance(x,str) or not x.strip() or len(x)>40 for x in favorites) or len(favorites)!=len(set(favorites)):
        raise ValueError('Invalid F1 favorites')
    f1['favorite_teams']=[x.strip().upper() for x in favorites]
    if len(f1['favorite_teams'])!=len(set(f1['favorite_teams'])):
        raise ValueError('Duplicate F1 favorites')
    nascar=value['nascar']
    if set(nascar)!=set(DEFAULT_NASCAR):
        raise ValueError('Invalid NASCAR settings')
    for key in ('show_countdown','show_standings','show_results','experimental_live','replay','show_demo_map'):
        if type(nascar[key]) is not bool:
            raise ValueError('Invalid NASCAR '+key)
    for key,low,high in (('rotation_seconds',5,3600),('refresh_seconds',60,3600),('broadcast_delay',0,120)):
        if type(nascar[key]) is not int or not low<=nascar[key]<=high:
            raise ValueError('Invalid NASCAR '+key)
    favorites=nascar['favorite_teams']
    if not isinstance(favorites,list) or any(not isinstance(x,str) or not x.strip() or len(x)>40 for x in favorites):
        raise ValueError('Invalid NASCAR favorites')
    nascar['favorite_teams']=[x.strip().upper() for x in favorites]
    if len(nascar['favorite_teams'])!=len(set(nascar['favorite_teams'])):
        raise ValueError('Duplicate NASCAR favorites')
    nhl=value['nhl']
    if not isinstance(nhl,dict) or set(nhl)!=set(DEFAULT_SETTINGS['nhl']):
        raise ValueError('Invalid NHL settings')
    teams=nhl['favorite_teams']
    if (not isinstance(teams,list) or
        any(not isinstance(t,str) or len(t)!=3 or not t.isalpha() or t!=t.upper() for t in teams) or
        len(teams)!=len(set(teams))):
        raise ValueError('Invalid NHL favorite teams')
    if nhl['mode'] not in ('favorite','fallback','all'):
        raise ValueError('Invalid NHL rotation mode')
    for key in ('refresh_seconds','rotation_seconds'):
        number=nhl[key]
        if type(number) not in (int,float) or not 5<=number<=3600:
            raise ValueError('Invalid NHL '+key)

    nba=value['nba']
    if not isinstance(nba,dict) or set(nba)!=set(DEFAULT_SETTINGS['nba']):
        raise ValueError('Invalid NBA settings')
    teams=nba['favorite_teams']
    if (not isinstance(teams,list) or
        any(not isinstance(t,str) or len(t)!=3 or not t.isalpha() or t!=t.upper() for t in teams) or
        len(teams)!=len(set(teams))):
        raise ValueError('Invalid NBA favorite teams')
    if nba['mode'] not in ('favorite','fallback','all'):
        raise ValueError('Invalid NBA rotation mode')
    for key in ('refresh_seconds','rotation_seconds'):
        number=nba[key]
        if type(number) not in (int,float) or not 5<=number<=3600:
            raise ValueError('Invalid NBA '+key)

    wnba=value['wnba']
    if not isinstance(wnba,dict) or set(wnba)!=set(DEFAULT_SETTINGS['wnba']):
        raise ValueError('Invalid WNBA settings')
    teams=wnba['favorite_teams']
    if (not isinstance(teams,list) or
        any(not isinstance(t,str) or len(t)!=3 or not t.isalpha() or t!=t.upper() for t in teams) or
        len(teams)!=len(set(teams))):
        raise ValueError('Invalid WNBA favorite teams')
    if wnba['mode'] not in ('favorite','fallback','all'):
        raise ValueError('Invalid WNBA rotation mode')
    for key in ('refresh_seconds','rotation_seconds'):
        number=wnba[key]
        if type(number) not in (int,float) or not 5<=number<=3600:
            raise ValueError('Invalid WNBA '+key)

    nfl=value['nfl']
    if not isinstance(nfl,dict) or set(nfl)!=set(DEFAULT_SETTINGS['nfl']):
        raise ValueError('Invalid NFL settings')
    teams=nfl['favorite_teams']
    if (not isinstance(teams,list) or
        any(not isinstance(t,str) or not 2<=len(t)<=3 or not t.isalpha() or t!=t.upper() for t in teams) or
        len(teams)!=len(set(teams))):
        raise ValueError('Invalid NFL favorite teams')
    if nfl['mode'] not in ('favorite','fallback','all'):
        raise ValueError('Invalid NFL rotation mode')
    for key in ('refresh_seconds','rotation_seconds'):
        number=nfl[key]
        if type(number) not in (int,float) or not 5<=number<=3600:
            raise ValueError('Invalid NFL '+key)

    cfb = value['cfb']
    if set(cfb) != set(DEFAULT_SETTINGS['cfb']):
        raise ValueError('Invalid college football settings')
    teams = cfb['favorite_teams']
    if (not isinstance(teams, list) or
            any(not isinstance(team, str) or team not in FBS_TEAM_IDS for team in teams) or
            len(teams) != len(set(teams))):
        raise ValueError('Invalid college football favorite schools')
    if cfb['mode'] not in ('favorite', 'fallback', 'all'):
        raise ValueError('Invalid college football rotation mode')
    for key in ('refresh_seconds', 'rotation_seconds'):
        seconds = cfb[key]
        if type(seconds) not in (int, float) or not 5 <= seconds <= 3600:
            raise ValueError('Invalid college football ' + key)

    for league in ('mls', 'nwsl'):
        soccer=value[league]
        if not isinstance(soccer,dict) or set(soccer)!=set(DEFAULT_SETTINGS[league]):
            raise ValueError('Invalid '+league.upper()+' settings')
        teams=soccer['favorite_teams']
        if (not isinstance(teams,list) or
            any(not isinstance(t,str) or not 2<=len(t)<=5 or
                    not t.isalpha() or t!=t.upper() for t in teams) or
            len(teams)!=len(set(teams))):
            raise ValueError('Invalid '+league.upper()+' favorite teams')
        if soccer['mode'] not in ('favorite','fallback','all'):
            raise ValueError('Invalid '+league.upper()+' rotation mode')
        if soccer['provider'] not in ('league_first','league_only','espn_only'):
            raise ValueError('Invalid '+league.upper()+' provider')
        for key in ('refresh_seconds','rotation_seconds'):
            number=soccer[key]
            if type(number) not in (int,float) or not 5<=number<=3600:
                raise ValueError('Invalid '+league.upper()+' '+key)

    english=value['english']
    if not isinstance(english,dict) or set(english)!=set(DEFAULT_SETTINGS['english']):
        raise ValueError('Invalid English football settings')
    if english['mode'] not in ('favorite','fallback','all'):
        raise ValueError('Invalid English football rotation mode')
    from .english_football import COMPETITIONS
    leagues=english['enabled_leagues']
    if not isinstance(leagues,list) or len(leagues)!=len(set(leagues)) or any(
            not isinstance(league,str) or league not in COMPETITIONS for league in leagues):
        raise ValueError('Invalid English football divisions')
    teams=english['favorite_teams']
    if not isinstance(teams,list) or len(teams)!=len(set(teams)) or any(
            not isinstance(team,str) or not team.startswith('espn:') or
            not team[5:].isdigit() for team in teams):
        raise ValueError('Invalid English football favorite clubs')
    for key in ('refresh_seconds','rotation_seconds'):
        number=english[key]
        if type(number) not in (int,float) or not 5<=number<=3600:
            raise ValueError('Invalid English football '+key)

    mlb=value['mlb']
    if not isinstance(mlb,dict):
        raise ValueError('Invalid MLB settings')
    # Older settings.json files predate the live-page split. Preserve them.
    current_keys=set(DEFAULT_SETTINGS['mlb'])
    allowed_legacy=(current_keys-{'favorite_teams'})|{'favorite_team'}
    if set(mlb) not in (current_keys,current_keys-{'live_classic_percent','live_matchup_percent'},
                        allowed_legacy,allowed_legacy-{'live_classic_percent','live_matchup_percent'}):
        raise ValueError('Invalid MLB settings')
    mlb=dict(mlb)
    if 'favorite_team' in mlb:
        mlb['favorite_teams']=[mlb.pop('favorite_team')]
    mlb=dict(DEFAULT_SETTINGS['mlb']) | mlb
    value=dict(value,mlb=mlb)
    for key in ('live_classic_percent','live_matchup_percent'):
        if type(mlb[key]) is not int or not 0<=mlb[key]<=100:
            raise ValueError(key+' must be between 0 and 100')
    if mlb['live_classic_percent']<1 or mlb['live_classic_percent']+mlb['live_matchup_percent']>100:
        raise ValueError('Invalid live screen allocation')
    teams=mlb['favorite_teams']
    if (not isinstance(teams,list) or not teams or
        any(not isinstance(t,str) or len(t)!=3 or not t.isalpha() or t!=t.upper() for t in teams) or
        len(teams)!=len(set(teams))):
        raise ValueError('Favorite teams must be a nonempty list of unique three-letter abbreviations')
    if mlb['mode'] not in ('favorite','fallback','all'):
        raise ValueError('Invalid rotation mode')
    for key in ('refresh_seconds','rotation_seconds'):
        number=mlb[key]
        if type(number) not in (int,float) or not 1<=number<=3600:
            raise ValueError(key+' must be between 1 and 3600 seconds')
    return json.loads(json.dumps(value))

def load_settings(directory):
    path=Path(directory)/'settings.json'
    if not path.exists():
        return json.loads(json.dumps(DEFAULT_SETTINGS))
    return validate_settings(json.loads(path.read_text(encoding='utf-8')))

def save_settings(directory,value):
    validated=validate_settings(value)
    # Existing storage already provides atomic replace and backup handling.
    save_config(directory,'settings',validated)
    return validated
