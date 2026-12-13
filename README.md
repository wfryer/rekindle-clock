# Rekindle Clock

Give an old Kindle a second life as an e-ink clock and temperature display for Home Assistant.

**Status:** Endless mode passed its first all-day test on a real Kindle Paperwhite 1 (about 18 hours 40 minutes, 1,121 updates, no failed fetches, and a clean low battery stop). The USB cable stop and wall charger tests are still pending.

A jailbroken Kindle shows four things, large and nothing else: the time, the date, an indoor temperature and the outdoor temperature. A small service on a Raspberry Pi (or any always-on computer) draws the picture from Home Assistant data. The Kindle fetches it over your home Wi-Fi and paints it on the screen.

## Why

E-ink reads well in daylight, has no glare, and uses almost no power to hold a picture. Plenty of old Kindles sit in drawers. This project keeps everything on your own network: no cloud service is needed for the display itself.

## How it works

```
Home Assistant  ->  picture-maker (Docker, on a Pi)  ->  Kindle (KUAL + eips)
   readings          draws a 758x1024 grayscale PNG        fetches and paints it
```

1. **picture-maker** is a small Python and Pillow service in a Docker container. It asks Home Assistant for two temperatures, draws the picture, and serves it on your home network only. It also tells the Kindle how many seconds remain until the next minute, so updates land on time.
2. **The Kindle kit** is a KUAL extension of plain shell scripts. A display loop stops the Kindle's own screen software, paints the picture with the built-in `eips` tool once a minute, and always restores the normal Kindle software when it stops.

## Design choices

1. **The Home Assistant token never goes on the Kindle.** Only picture-maker holds it, in a `.env` file that is never committed. The Kindle only ever sees a picture.
2. **Least privilege.** Use a separate non-admin Home Assistant user and a long-lived token for it.
3. **Hardened container.** picture-maker runs as a non-root user with a read-only filesystem and dropped Linux capabilities.
4. **Safe on old hardware.** The scripts are written for the very old BusyBox shell on a 2012 Kindle Paperwhite. They avoid commands it lacks, fetch a good picture before changing anything, and restore the Kindle's software on every exit path.
5. **Honest display.** A reading older than three hours shows "n/a". If the Kindle cannot reach picture-maker for five minutes, it shows a large NO SIGNAL picture instead of a frozen clock that looks correct.

## Tested hardware

| Part | Tested |
|---|---|
| Kindle | Paperwhite 1 (2012), firmware 5.6.1.1, jailbroken, with KUAL |
| Server | Raspberry Pi with Docker |
| Home Assistant | Home Assistant OS, 2026.11 |
| Sensors | A Zigbee temperature sensor indoors; the Open-Meteo integration outdoors |

Other Kindles may work with small changes, especially screen size. Reports are welcome.

## KUAL buttons

| Button | What it does |
|---|---|
| Fetch test | Checks the Kindle's tools and network and downloads one picture. Changes nothing. |
| Display test (10 min) | Runs the display for 10 minutes, then restores the normal Kindle screen by itself. |
| Display endless (stop: plug in USB) | Runs the display with no time limit. |

### Stopping endless mode

Plug the Kindle's USB cable into a computer and leave it for at least 70 seconds. The loop sees that the computer has taken over the Kindle's storage, stops painting, and waits. Eject the Kindle on the computer, unplug the cable, and the normal home screen returns.

A plain wall charger is not a computer, so it should not stop the display. Test this with your own charger before relying on it.

Emergency exit at any time: hold the power button for about 20 seconds. The Kindle reboots and nothing is erased.

## Setup overview

The steps are summarized below. The endless mode test checklist is in kindle/docs/endless-soak-test.md.

1. Jailbreak your Kindle with the community guides, install the hotfix and KUAL. Only do this to a device you own, and never factory reset it afterward.
2. In Home Assistant, create a non-admin user and a long-lived token for it.
3. On your Pi, copy the example settings to `.env`, add the token, and start picture-maker with Docker.
4. Check `/health` from a phone on the same Wi-Fi.
5. Plug the Kindle into your Mac and run `sh deploy/deploy-kindle.sh --dry-run`, then `sh deploy/deploy-kindle.sh`. The script backs up the Kindle's extension folder first, asks before copying, and never deletes anything.
6. Set `SERVER_HOST` in `kindle.conf` on the Kindle to your Pi's address.
7. Run Fetch test, then Display test, then Display endless.

## Tests

The Kindle scripts are tested in a BusyBox 1.36.1 Docker simulation that fakes the Kindle's tools, including pulling the USB drive away mid-run:

```
python3 kindle/tests/run_sim.py
```

A simulation is not the real Kindle. Each feature was also tested on real hardware before being called working.

## Safety notes

1. An old lithium battery on a charger around the clock can swell. Use a plain 5V charger, check the back cover now and then, and stop using it if it bulges.
2. Keep your Pi's address, Wi-Fi names and your token out of screenshots and issues.

## Roadmap

1. Smart hours: show the clock only during the hours you choose, with a sleeping screen otherwise.
2. A battery-saving mode: check in every 30 minutes with Wi-Fi off in between, using pre-drawn pictures for each minute.
3. An experiment with letting the Kindle sleep between minutes, for weeks between charges.

## Related projects

This project was built from its own requirements, not forked from another. Afterward, these related projects turned up, and they are well worth a look:

1. [kindle-dash](https://github.com/pascalw/kindle-dash): a low-power Kindle dashboard driven by shell scripts.
2. [hass-lovelace-kindle-screensaver](https://github.com/sibbl/hass-lovelace-kindle-screensaver): renders a Home Assistant dashboard view to an image for a Kindle.
3. [hass-eink-dashboard](https://github.com/cryptomilk/hass-eink-dashboard): a Home Assistant custom component that renders e-ink images from entity state.
4. [kual-dashboard-ha](https://github.com/4dcu-be/kual-dashboard-ha): a KUAL extension that reads the Home Assistant API on a Paperwhite 3.
5. [Kindle Side Card](https://www.producthunt.com/products/kindle-side-card): a local-first Kindle dashboard with a Python renderer.

## Credits

Created by [Wes Fryer](https://wesfryer.com), with help from Claude AI and Claude Code by Anthropic. More about my learning journey with AI, including more vibe coding projects, is at [ai.wesfryer.com](https://ai.wesfryer.com).

Read the full write-up: [Introducing Re-Kindle Clock](https://wfryer.substack.com/p/introducing-re-kindle-clock)

Kindle is a trademark of Amazon. This project is not affiliated with or endorsed by Amazon.

## License

MIT. See LICENSE.
