# How the Factrack format changes

Factrack is meant to be a shared standard that many apps, servers and note repositories rely on, possibly for many
years and possibly after its first authors stop working on it. These rules keep it stable and open.

## What is the standard

- [`SPEC.md`](SPEC.md), the schemas in [`schema/`](schema/) and the test vectors in [`tests/vectors/`](tests/vectors/)
  together define the format. The libraries and tools are implementations of it, not the definition.
- The prose and the vectors are both normative. When they disagree, implementations follow the vectors until the
  disagreement is resolved (SPEC 1).

## Proposing a change

1. **Open an issue** labelled `spec`, describing the problem it solves and who it helps. Bug reports about the spec
   (an ambiguity, a contradiction, a vector that disagrees with the text) use the same label.
2. **Open a pull request** that changes, together:
   - the text of `SPEC.md`;
   - the schemas, if a file's shape changes;
   - `tests/make_vectors.py` and the regenerated vectors, so the new behaviour is pinned;
   - the Python, JavaScript and Dart libraries, so all three pass every vector.
   A change that can't be expressed as a vector needs a sentence in the pull request explaining why.
3. **Leave it open for comment for at least 14 days** for anything beyond a typo or a clarification that changes no
   behaviour. Say in the pull request which apps or repositories it affects.
4. **Merge** once the maintainers agree and CI passes.

## Versions

Versions follow SPEC 11.2. A minor version (0.2 → 0.3) only adds. Anything that would change what an existing file
means, or the expected output of an existing vector, is a new major version. Released versions are tagged
(`spec-v0.2`), and their documents, schemas and vectors are never edited afterwards except to fix typos.

**Road to 1.0.** 0.x versions may still change in small ways as the first apps ship. Version 1.0 is declared once at
least two independent apps implement the Reader class, and every rule has been exercised by real use. From 1.0 on,
SPEC 11.2 applies strictly.

## Maintainers

The maintainers are listed in [`MAINTAINERS.md`](MAINTAINERS.md). Any maintainer may merge a change that follows the
process above. If the maintainers stop responding for 90 days, anyone may fork the repository and continue the
standard under the same rules; the license allows it, and [docs/IF-DEVELOPMENT-STOPS.md](docs/IF-DEVELOPMENT-STOPS.md)
explains how.

## Names

"Factrack" names this format. Implementations may say they "support Factrack" or "show Factrack notes" when they
conform to at least the Player class, and should say which classes they implement.
