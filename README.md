# kindle-display

An old jailbroken Kindle Paperwhite (first generation, 758 x 1024 screen) used as a wall display. It shows four things, large, in pure black on white:

- the time, 12 hour, with a small AM or PM
- the date, for example "Wednesday, December 9"
- the sunroom temperature
- the outside temperature

It is local first. A small program on a Raspberry Pi at home ("picture-maker") draws the picture from Home Assistant readings and serves it on the home network. The Kindle fetches the picture and paints it. Nothing here needs the internet, except whatever weather service Home Assistant itself uses for the outside reading.

## What is in this folder

| Folder | What it is |
|---|---|
| `picture-maker/` | The Pi program: Python, Pillow and a tiny web server, run in Docker |
| `picture-maker/tests/` | Unit tests. They use a fake Home Assistant, never the real one |
| `picture-maker/reference/make_layout.py` | The approved layout script the drawing code comes from |
| `kindle/kindle-display/` | The KUAL extension for the Kindle (test buttons so far) |
| `kindle/tests/` | A simulated Kindle: runs the Kindle scripts in a BusyBox shell with fake Kindle tools |
| `deploy/` | `deploy.sh` and `rollback.sh` for the Pi, `deploy-kindle.sh` for the Kindle, run from the Mac |
| `previews/` | Sample pictures to look at |

## How the picture maker works

It has three web addresses on port 8099:

- `/kindle.png` is the picture, drawn fresh with the Pi's clock at the moment it is asked for. It is 758 x 1024, 8-bit grayscale, not interlaced.
- `/health` says `ok`, and whether Home Assistant answered.
- `/seconds-to-next-minute` is a whole number from 3 to 62. The Kindle's own clock is wrong, so the Kindle uses this to wake just after each new minute.

It asks Home Assistant for the two readings at most once every 20 seconds, and gives up on a request after 5 seconds.

A reading shows "n/a" when Home Assistant says it is unavailable or unknown, when it is missing, or when it is too old. Too old means more than 3 hours, for both the sunroom and outside. If Home Assistant cannot be reached, the last good reading stays on screen until it becomes too old. Last good readings are kept in memory only, so after a restart both show "n/a" until Home Assistant first answers.

Temperatures are whole degrees F, rounded half up, and never "-0°F". A Celsius reading is converted.

## Settings

There are two settings files, and git ignores both. Never commit them.

- **`.env`** holds `HA_URL` (Home Assistant's address) and `HA_TOKEN` (a long lived access token). See `.env.example`. On the Pi it lives in the picture-maker folder, and you create it yourself. Keep it readable by your user only (`chmod 600`).
- **`picture-maker/config.yaml`** holds which entity to read for each line, whether to use the entity's state or one of its attributes, the "too old" limits, the port and the time zone. See `picture-maker/config.example.yaml`. To swap the outside reading to a local sensor later, edit only the `outside:` section.

## Run the tests (on the Mac)

You need Python with the packages in `picture-maker/requirements.txt`, and the DejaVu Sans Bold font. Point `FONT_PATH` at the font file if it is not at the Linux location the code expects.

```
cd picture-maker
FONT_PATH=/path/to/DejaVuSans-Bold.ttf python -m unittest discover -s tests -t . -v
```

Or run them inside the Docker image, which has the font built in:

```
cd picture-maker
docker build -t picture-maker:local .
docker run --rm --read-only --tmpfs /tmp \
  -v "$PWD/tests:/app/tests:ro" -v "$PWD/reference:/app/reference:ro" \
  -v "$PWD/config.example.yaml:/app/config.example.yaml:ro" \
  picture-maker:local python -m unittest discover -s tests -t .
```

To test the Kindle scripts in a simulated Kindle (needs Docker; takes about 15 minutes, because the loop really runs with shortened minutes):

```
docker pull busybox:1.36.1
python3 kindle/tests/run_sim.py
```

To redraw the sample pictures in `previews/`:

```
cd picture-maker
FONT_PATH=/path/to/DejaVuSans-Bold.ttf python -m tools.make_previews ../previews
```

## First time on the Pi

Do this once, by hand, on the Pi:

1. Make the folder: `mkdir -p ~/picture-maker`
2. Create `~/picture-maker/.env` with your `HA_URL` and `HA_TOKEN` lines, then run `chmod 600 ~/picture-maker/.env`.
3. If the Home Assistant name in `HA_URL` ends in `.local`, it may not work from inside Docker. The deploy script checks this for you, and tells you to use Home Assistant's IP address instead if it fails.

On the Mac:

1. Copy `deploy/hosts.local.example` to `deploy/hosts.local`, and put the Pi's SSH name in it.
2. Copy `picture-maker/config.example.yaml` to `picture-maker/config.yaml`, and check the entity names.

## Deploy

From the Mac, in this folder:

```
deploy/deploy.sh --dry-run
```

This prints every step without connecting to the Pi or changing anything. When it looks right:

```
deploy/deploy.sh
```

Before it changes anything, it:

1. checks Docker, the `.env` (present, not the placeholder) and port 8099
2. makes a dated backup on the Pi, such as `~/2026-12-10_picture-maker`, and saves the previous image

Then it:

1. copies the files to a staging folder and validates the compose file
2. builds a candidate image and runs the unit tests inside it
3. checks `config.yaml` and test-renders a PNG
4. proves the Home Assistant address resolves inside a container on the Pi
5. starts only the picture-maker container (separate compose project `picture-maker`, restart policy `unless-stopped`)
6. checks `/health` and `/kindle.png`

It never touches the other containers or their ports.

## Roll back

```
deploy/rollback.sh --dry-run
deploy/rollback.sh
```

This stops and removes only the picture-maker container. It moves the current folder aside (it keeps it, it does not delete it), then puts back the most recent backup and the previous image. It starts the previous version again only if it was running before that deploy. To pick an older backup, give its name: `deploy/rollback.sh 2026-12-10_picture-maker`.

## The Kindle side (work in progress)

Copy the extension to the Kindle with `deploy/deploy-kindle.sh` (try `--dry-run` first). It backs up the Kindle's copy to a dated folder on the Mac, asks before copying, and never copies or overwrites `kindle.conf`.

The Kindle's settings live in `kindle.conf` in the extension folder on the Kindle: the Pi's address, the port, `MAX_MINUTES` and `FULL_REFRESH_EVERY`. Only `kindle.conf.example` is in git; the real file stays off it.

The buttons are:

- **Survey device** writes `survey.log`.
- **Background test** proves a job keeps running after KUAL returns.
- **Hold picture 60s** stops the Kindle's screen software, shows a test picture for 60 seconds, then restores it.
- **Fetch test** asks the Pi for `/health`, `/seconds-to-next-minute` and `/kindle.png`, checks the answers and writes `fetch_test.log`. It stops nothing and paints nothing. Turn Wi-Fi on yourself first.
- **Display test (10 min)** runs the real display loop for 10 minutes: it stops the screen software, paints the Pi's picture each minute, then puts everything back by itself. It writes `display.log`. Run it with the USB cable unplugged.

There is no button for an endless run yet. Nothing starts at boot.

If the Kindle ever gets stuck on a picture:

1. Wait 3 minutes.
2. Then hold the power button for about 20 seconds, until the screen flashes or goes blank, and let go.
3. The Kindle restarts by itself and comes back to the normal home screen.

**Firmware updates:** Amazon's last firmware for this model is 5.6.1.1, so no update is expected. To be extra safe, do not leave any file named `update*.bin` on the Kindle's USB drive. A Kindle installs such a file when it finds one there.

## Security

- The program listens on the home network only. Do not forward its port on the router.
- The token is only ever sent to Home Assistant, in the request header. It is never logged, drawn or included in an error message, and a test checks this.
- The container runs as an ordinary user with a read-only filesystem and no extra privileges.

## License

MIT. See `LICENSE`.
