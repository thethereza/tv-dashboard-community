"""Local MPRIS bridge. Run with /usr/bin/python3 on the spotifyd user's bus."""
import json,sys
import dbus
bus=dbus.SessionBus()
names=sorted(str(n) for n in bus.list_names())
players=[n for n in names if n.startswith('org.mpris.MediaPlayer2.spotifyd')]
controls=[n for n in names if n.startswith('rs.spotifyd.instance')]
command=sys.argv[1] if len(sys.argv)>1 else 'status'
if command=='transfer':
    if not controls: raise SystemExit('Spotifyd is not connected')
    dbus.Interface(bus.get_object(controls[0],'/rs/spotifyd/Controls'),'rs.spotifyd.Controls').TransferPlayback()
if not players:
    if command not in {'status','transfer','pause_only'}:raise SystemExit('Spotifyd is not the active playback device')
    print(json.dumps({'connected':False,'available':bool(controls)}));raise SystemExit(0)
obj=bus.get_object(players[0],'/org/mpris/MediaPlayer2')
player=dbus.Interface(obj,'org.mpris.MediaPlayer2.Player')
props=dbus.Interface(obj,'org.freedesktop.DBus.Properties')
if command in {'pause','skip','previous'}:
    {'pause':player.PlayPause,'skip':player.Next,'previous':player.Previous}[command]()
elif command=='pause_only':
    player.Pause()
elif command not in {'status','transfer'}:raise SystemExit('Unknown command')
p=props.GetAll('org.mpris.MediaPlayer2.Player');m=p.get('Metadata',{})
print(json.dumps({'connected':True,'title':str(m.get('xesam:title','Spotify')),'artist':' · '.join(m.get('xesam:artist',[])), 'album':str(m.get('xesam:album','')),'image_url':str(m.get('mpris:artUrl','')),'duration':int(m.get('mpris:length',0))/1000000,'position':int(p.get('Position',0))/1000000,'paused':str(p.get('PlaybackStatus'))!='Playing','can_pause':bool(p.get('CanPause',False)),'can_next':bool(p.get('CanGoNext',False)),'can_previous':bool(p.get('CanGoPrevious',False))}))
