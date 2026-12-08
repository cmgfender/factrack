# Factrack privacy policy

_Last updated: 8 December 2026_

This policy covers the Factrack app for Apple TV and iPhone and the open-source Factrack server and libraries.

## The short version

Factrack does not collect, sell or share any data about you. There are no accounts, no analytics, no ads and no
tracking.

## Where your media is

The app plays your videos from one place at a time: Plex, or (experimental) Jellyfin, Emby or media folders shared
by your own Factrack server. Choosing a new place replaces the old one, and its sign-in is removed.

## What stays on your Apple TV or iPhone

- **Your media sign-in.** For Plex, Plex gives the app a sign-in token. For Jellyfin or Emby, you sign in with Quick
  Connect or your user name and password; the app keeps only the token the server gives back, never your password.
  The token and your server's address are kept in the device's Keychain only (not iCloud) and are only ever sent
  to the place they came from.
- **Your settings,** such as note size and corner, which notes you see, and your Factrack server's address. They are
  saved on your Apple TV. If you turn on "This Apple TV" facts, your choice of AI service and model and your yes to
  what is sent are also kept in your iCloud, so your other Apple TVs use the same settings.
- **Your votes.** Your 👍 and 👎 are kept on the device, so a fact you hid stays hidden.
- **A list of which of your titles have notes,** so the Home screen row, badges and Top Shelf show quickly, and
  copies of the latest notes lists, so notes show even when a source is slow. They stay on your Apple TV.

## On iPhone

- **The microphone, only when you sync by hand.** If you tap Listen, or type the time from your player, the app
  listens to the dialogue while it is open to find where you are in the title. The words are worked out on the iPhone
  by Apple's on-device speech recognition and compared with lines in that title's facts. No audio or words are
  recorded, kept or sent anywhere. Listening stops once your place is found, when you tap Stop listening, or when the
  app closes. Typing the time and tapping a line work without the microphone.
- **Live Activities.** The fact on screen and the countdown to the next one show on your Lock Screen and in the
  Dynamic Island. They are made on the iPhone; you can turn them off in the app's Settings.
- **Pairing with your Factrack server.** The iPhone sends your server its device name and gets a token back, kept in
  the iPhone's Keychain. You can unpair in the app, or remove the phone in the server's Settings.

## Who the app talks to

- **Your media server,** to sign you in, show your libraries and play your media: Plex (plex.tv and your Plex
  servers), your Jellyfin or Emby server, or your Factrack server for media folders. Like any player app, your media
  server sees what you browse and play. Plex's privacy policy applies to Plex:
  https://www.plex.tv/about/privacy-legal/
- **Your own Factrack server,** if you add one. It runs on your own hardware; nothing it holds is sent to us.
- **The Factrack Community notes repository on GitHub,** to download notes. Like any website, GitHub sees the
  request's network address. GitHub's privacy statement applies:
  https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement
- **Wikipedia and Wikidata,** to find a title's article and show the proof behind a fact. Like any website, they
  see the request's network address. If you turn on "Search the web too" for facts made on your Apple TV, the app
  also reads up to five public web pages about the title. Nothing about you is sent to them.
- **The AI service you pick, only if you turn on "This Apple TV" facts.** That writes notes on your Apple TV using
  your own Claude (Anthropic), Gemini (Google) or OpenAI account and API key. To write notes, the app sends that
  service the title, public Wikipedia and web text about it, and the subtitles of the file you chose. That service's
  own privacy policy applies. Nothing is sent to an AI service unless you add a key, tick the box agreeing to what is
  sent, and ask for notes. We never see your key or what is sent.
- **Your iCloud, only if you use "This Apple TV" facts.** Your API key is kept in your iCloud Keychain, and the notes
  you make are kept in your own private iCloud database so they show on your other Apple TVs and your iPhone. Only you can read
  them; we cannot.
- **GitHub, only if you sign in to send your votes.** Your 👍 and 👎 are then posted as public reactions, under your
  GitHub account, on the community notes repository. The sign-in token is kept in the device's Keychain. Signing out
  removes it; reactions already posted stay public on GitHub until you remove them there.
- **Apple,** for your Factrack subscription and free trial. Apple handles the payment; we never see your payment
  details or Apple Account.

## Removing your data

Everything Factrack keeps is on your Apple TV or iPhone, or in your own iCloud, so you are in control of it:

- **Sign out** (Settings › Your media) removes your Plex, Jellyfin or Emby sign-in, your media server's address, the
  saved list of your titles and the Top Shelf from this Apple TV. To end the sign-in on the server's side too, remove the
  device in your Plex, Jellyfin or Emby settings.
- **Forget My Key** (Settings › Where facts come from › This Apple TV) deletes your AI key from your iCloud Keychain
  and withdraws your yes to sending data to the AI service. You can say yes again at any time.
- **Sign out of GitHub** (Settings › Votes) removes the token. **Unpair** removes your Factrack server from the iPhone.
- Deleting the app removes everything stored on that device, and a fresh install starts signed out. To remove the
  factracks you made from your iCloud, use iCloud storage settings on any of your Apple devices.
- We hold no copy of any of this, so there is nothing for us to delete. If you have a question, ask us at the link
  below.

## Notes you share

If you contribute a trivia note, you do it through GitHub, in public, under your GitHub account. Shared notes are
licensed CC BY-SA 4.0.

## Children

Factrack collects no personal information from anyone, including children.

## Changes and contact

If this policy changes, the new version will be posted here with a new date. Questions:
https://github.com/cmgfender/factrack/discussions
