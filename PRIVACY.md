# Factrack privacy policy

_Last updated: 3 December 2026_

This policy covers the Factrack app for Apple TV and the open-source Factrack server and libraries.

## The short version

Factrack does not collect, sell or share any data about you. There are no accounts, no analytics, no ads and no
tracking.

## What stays on your Apple TV

- **Your Plex sign-in.** When you link Plex, Plex gives the app a sign-in token. It is kept on your Apple TV and is
  only ever sent to Plex and to the Plex servers you choose to watch from.
- **Your settings.** Things like note size, corner and how many notes you see are saved on your Apple TV.
- **A list of which of your titles have notes,** so the Home screen row and badges show quickly. It stays on your
  Apple TV.

## Who the app talks to

- **Plex** (plex.tv and your Plex servers), to sign you in, show your libraries and play your media. Plex's own
  privacy policy applies to that: https://www.plex.tv/about/privacy-legal/
- **Your own Factrack server,** if you add one. It runs on your own hardware; nothing it holds is sent to us.
- **The Factrack Community notes repository on GitHub,** to download notes. Like any website, GitHub sees the
  request's network address. GitHub's privacy statement applies:
  https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement
- **The AI service you pick, only if you turn on Local mode.** Local mode writes notes on your Apple TV using your
  own Claude (Anthropic), Gemini (Google) or OpenAI account and API key. To write notes, the app sends that service the
  title, public Wikipedia and web text about it, and the subtitles of the file you chose. That service's own privacy
  policy applies. Nothing is sent to an AI service unless you add a key and ask for notes. We never see your key or
  what is sent.
- **Your iCloud, only if you use Local mode.** Your API key is kept in your iCloud Keychain, and the notes you make
  are kept in your own private iCloud database so they show on your other Apple TVs. Only you can read them; we
  cannot.
- **Apple,** for your Factrack subscription and free trial. Apple handles the payment; we never see your payment details or
  Apple Account.

## Notes you share

If you contribute a trivia note, you do it through GitHub, in public, under your GitHub account. Shared notes are
licensed CC BY-SA 4.0.

## Children

Factrack collects no personal information from anyone, including children.

## Changes and contact

If this policy changes, the new version will be posted here with a new date. Questions:
https://github.com/cmgfender/factrack/discussions
