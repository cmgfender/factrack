# Factrack

Open, community-made trivia tracks for movies and TV: short, sourced notes that pop up at the right moment while you
watch, like AMC's Story Notes or Pop-Up Video.

A **Factrack** is one plain JSON file per movie or episode. Any player, server or tool can read it. This repo holds
the format and the community's tracks, so the tracks stay useful no matter which apps come and go.

- **The format:** [SPEC.md](SPEC.md) and the JSON Schema in [`schema/`](schema/)
- **The tracks:** [`tracks/`](tracks/)
- **Make tracks for your own library:** [factrack-server](https://github.com/cmgfender/factrack-server)
- **Contribute:** [CONTRIBUTING.md](CONTRIBUTING.md)

## Licenses

Tracks are [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), so anyone can use them, including in
apps, as long as they credit Factrack and share changes alike. The spec and schema are MIT.
