# Releasing the libraries

One tag publishes all three libraries, and only after they pass every vector:

| Language | Registry | Package | Install |
| --- | --- | --- | --- |
| Python | PyPI | `factrack-client` | `pip install factrack-client` |
| JavaScript | npm | `factrack` | `npm install factrack` |
| Dart / Flutter | pub.dev | `factrack` | `dart pub add factrack` |

All three names were free on 2026-12-01.

## Each release

1. Set the same version in `sdk/python/pyproject.toml`, `sdk/js/package.json` and `sdk/dart/pubspec.yaml`, and add
   a section to each `CHANGELOG.md`.
2. Merge to `main`.
3. Tag and push: `git tag v0.2.0 && git push origin v0.2.0`.

The **Release libraries** workflow checks that the tag and the three versions agree, runs every test, then
publishes. If the versions disagree, nothing is published.

## One-time setup

No passwords or tokens are stored in the repository. Each registry trusts this repository's release workflow
instead ("trusted publishing"). The repository must be public for npm provenance.

**PyPI.** Sign in at pypi.org, open *Your account > Publishing > Add a new pending publisher*, and enter:
project `factrack-client`, owner `cmgfender`, repository `factrack`, workflow `release.yml`, environment `pypi`.

**npm.** The first version has to be published by hand, because npm only lets you configure trusted publishing on
a package that exists: `cd sdk/js && npm login && npm publish --access public`. Then open the package's
*Settings > Trusted publishing* on npmjs.com and add GitHub Actions with owner `cmgfender`, repository `factrack`,
workflow `release.yml`, environment `npm`.

**pub.dev.** The first version is also published by hand: `cd sdk/dart && dart pub publish`. Then open the
package's *Admin > Automated publishing*, enable publishing from GitHub Actions, set repository `cmgfender/factrack`
and tag pattern `v{{version}}`.

**GitHub.** Create two environments under *Settings > Environments*: `pypi` and `npm`. Adding yourself as a
required reviewer on them makes every release wait for your click.
