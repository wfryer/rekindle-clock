# Endless mode: soak test checklist

This is for the KUAL button "Display endless (stop: plug in USB)". It runs the
clock picture with no time limit. Plugging the Kindle's USB cable into a
computer is the stop signal.

Emergency way out at any time: hold the power button about 20 seconds. The
Kindle reboots and nothing is erased.

Do these steps in order. Do not skip step 3: if a wall charger triggered the
stop signal, endless mode would stop itself every time you plugged it in.

## Before you start

1. Run the deploy script on the Mac (see the end of this page).
2. Eject the Kindle in Finder and unplug the cable.
3. Turn Wi-Fi on yourself and check it is connected.

## 1. Short run, unplugged

1. KUAL > Kindle Display > Display endless (stop: plug in USB).
2. Watch for a few minutes. The clock should appear and change each minute.
3. Check the time matches your phone.

## 2. Prove the stop works (Mac cable)

1. With the loop running, plug the USB cable into the Mac.
2. The Kindle shows its USB drive screen and the drive appears in Finder.
   The loop has now stopped painting and is waiting.
3. Eject the Kindle in Finder, then unplug the cable.
4. Within about 15 seconds the normal Kindle home screen should come back.
5. Plug in again and open extensions/kindle-display/display.log. Near the
   end you should see "stopped: usb cable" inside a block that starts with
   "---- copy of the RAM log for this endless run ----". Eject and unplug.

## 3. Prove a wall charger does NOT stop it

1. Start Display endless again, unplugged.
2. Plug the Kindle into a plain 5V wall charger (not a computer).
3. Watch for 5 minutes. The clock must keep updating and the USB drive
   screen must not appear.
4. If the USB drive screen appears or the home screen comes back, stop here.
   Endless mode cannot run on that charger.

## 4. Overnight

1. Leave it running on the wall charger overnight.

## 5. Morning checks

1. Does the screen time match your phone?
2. Any ghosting (faint old numbers)? A full refresh happens about every 30
   minutes, so some faint shadow between those is normal.
3. Look at the back cover. If there is any swelling or bulging, unplug it,
   stop using it on the charger, and do not press on it.
4. If the screen shows NO SIGNAL, the Kindle could not reach the picture
   server for 5 minutes in a row. It keeps trying and clears the marker by
   itself when the server answers again.

## 6. Check the Pi's request log (read only)

On the Pi, look at the picture-maker container's log, for example with
`docker logs --since 12h` and the container's name. You should see a steady
pattern of about one picture request per minute through the night. Do not
restart or change the container for this check.

## 7. Stop it with the cable

1. Plug the USB cable into the Mac. Eject, unplug, and check the home screen
   comes back.
2. Plug in again and read extensions/kindle-display/display.log. While the
   loop runs it writes only one "summary:" line about every hour (cycle count,
   uptime, battery, charging state, Wi-Fi state, failed fetches and full
   refreshes), then one copy of its RAM log when it stops.

## Settings for endless mode

These go in kindle.conf on the Kindle. You do not need to add them: when
they are missing, the defaults below are used.

| Setting | Default | What it does |
| --- | --- | --- |
| FAIL_MARKER_AFTER | 5 | Failed fetch cycles in a row before NO SIGNAL is shown |
| LOW_BATTERY_STOP | 8 | Battery percent at or below which, for 3 cycles in a row without rising, endless mode stops and gives the Kindle back |

The "Display endless" button always runs with no time limit, whatever
MAX_MINUTES says. The "Display test (10 min)" button still always runs 10
minutes.

## Other ways it stops

1. Low battery, as above. The log says "stopped: low battery".
2. If the very first picture cannot be fetched, it does not start at all and
   the normal screen stays as it was.
3. It does not start again by itself after a reboot or power loss. Tap the
   button again.

## Deploy and undo

Deploy, on the Mac, from the repo folder, with the Kindle plugged in:

```
sh deploy/deploy-kindle.sh --dry-run
sh deploy/deploy-kindle.sh
```

Undo: the deploy script makes a dated backup folder next to the repo, named
like "2026-12-11 kindle-display-backup". Copy that folder back over
extensions/kindle-display on the Kindle.
