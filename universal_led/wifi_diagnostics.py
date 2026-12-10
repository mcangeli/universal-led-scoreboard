"""Read-only NetworkManager diagnostics. Never expose saved Wi-Fi secrets."""
from __future__ import annotations
import subprocess

def _nmcli(*args):
    try:
        result=subprocess.run(['nmcli','--terse','--escape','yes',*args],
                              capture_output=True,text=True,timeout=4,check=False)
        return result.stdout if result.returncode==0 else None
    except (OSError,subprocess.TimeoutExpired):
        return None

def _split_nmcli(line):
    """Parse nmcli terse rows while preserving escaped colons in names."""
    parts=[];field='';escaped=False
    for char in line:
        if escaped:
            field+=char;escaped=False
        elif char=='\\':
            escaped=True
        elif char==':':
            parts.append(field);field=''
        else:
            field+=char
    parts.append(field)
    return parts

def wifi_status():
    """Read-only connectivity and hotspot snapshot, adapted from MLB configurator."""
    state=_nmcli('--fields','WIFI','general')
    device=_nmcli('--fields','DEVICE,TYPE,STATE,CONNECTION','device','status')
    if state is None or device is None:
        return {'available':False,'state':'unavailable','devices':[],
                'connected':False,'hotspot_active':False,'setup':'not enabled'}
    devices=[]
    for line in device.splitlines():
        parts=_split_nmcli(line)
        if len(parts)<4 or parts[1]!='wifi':
            continue
        devices.append({'device':parts[0],'state':parts[2],
                        'connection':':'.join(parts[3:]) if parts[2]=='connected' else ''})
    # Verify the provisioned AP mode without accessing saved secrets.
    mode=_nmcli('--get-values','802-11-wireless.mode','connection','show','Universal-LED-Setup')
    configured=mode is not None and mode.strip()=='ap'
    hotspot=configured and any(d['connection']=='Universal-LED-Setup' for d in devices)
    connected=any(d['state']=='connected' for d in devices)
    return {'available':True,'state':state.strip().splitlines()[-1] if state.strip() else 'unknown',
            'devices':devices,'connected':connected,'hotspot_active':hotspot,
            'setup':'enabled' if configured else 'not enabled'}
