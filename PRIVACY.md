# Factrack privacy policy

Updated December 21, 2026

This policy covers Factrack for Apple TV and iPhone, its optional Live Activity service, and the open-source server and libraries. Features vary by version. You can use Factrack without creating a Factrack account. The apps have no advertising or advertising tracking. We don’t sell personal data.

## Your library and playback

You choose your media source. Plex, Jellyfin, Emby or your own Factrack server receives requests to sign in, browse and play media. The service can see what you request and play. See [Plex’s privacy policy](https://www.plex.tv/about/privacy-legal/) if you use Plex. The app stores the media sign-in token in the device Keychain. Connecting a different media source replaces the previous sign-in.

When you pair an iPhone with your Factrack server, the phone supplies its device name and saves a pairing token in the Keychain. Your server can tell the app which title and player are active and the playback position.

The apps save preferences and cache library and fact information on your device. Apple TV uses this information for Home, badges and Top Shelf. Watch Anything can remember your place. Preferences and recent votes, including the text of the facts you rate, can sync between your devices through iCloud.

## Following on iPhone

You can enter a playback time manually. If you choose to listen, on-device speech recognition matches dialogue to your place in a title. Listening stops when the app goes into the background. Factrack doesn’t save or upload microphone audio or recognized words. If you scan the clock on your TV, the image is processed on your iPhone and isn’t saved or uploaded.

## Live facts on the Lock Screen

This feature is optional. The in-app timeline works without it. Anyone who sees your Lock Screen may see the title and facts. A private collection selected in Watch Anything requires a separate choice for that title.

To deliver facts while the phone is locked, your iPhone sends selected fact text and identifiers, playback times, temporary session keys and an Apple Live Activity push token to Factrack’s delivery service on Cloudflare. The text can reveal what you’re watching. Your video, audio, library password, media server address and media sign-in token are not part of the schedule.

For Apple TV timing, iCloud shares temporary matching information between your devices. Apple TV sends playback position, speed and playback changes to the service. A compatible paired server can also provide timing. In manual mode, the phone supplies it. Cloudflare processes network addresses for traffic limits. Apple Push Notification service delivers updates.

The connection check expires after 30 seconds. Each activated schedule lasts at most eight hours. The service requests removal of active session data when playback ends, when you turn off live facts or when the schedule expires. Lost connectivity and retries can delay cleanup. The active schedule limit does not mean every backup disappears within eight hours. Cloudflare’s storage can retain recovery history for up to 30 days. See [Cloudflare’s recovery documentation](https://developers.cloudflare.com/durable-objects/api/sqlite-storage-api/), [Cloudflare’s privacy policy](https://www.cloudflare.com/privacypolicy/) and [Apple’s privacy policy](https://www.apple.com/legal/privacy/).

Turn off **Live facts on the Lock Screen** in Factrack’s iPhone Settings to stop new schedules, end the card and request removal of the current session. If your phone can’t reach the service, expiry still applies.

## Fact sources, reactions and purchases

- The app downloads facts from the community on GitHub or other collections you select. The host receives the requested path and network address. A request can identify a title. Opening a source takes you to that site.
- The apps can contact Wikipedia and Wikidata to find references. Optional web research can request other public pages about a title.
- If you set up fact generation on Apple TV, choose a provider and approve what is sent first. The app tests your key with that provider. For generation, the provider can receive the title, reference material and subtitles from the selected file. Optional web research can include additional articles. Anthropic, Google or OpenAI handles those requests under its own terms. Your key is stored in iCloud Keychain. Generated facts are stored in your private iCloud database. Your provider, model and permission settings can sync through iCloud.
- Signing in to share votes on GitHub is optional. Past and future eligible community votes can appear as public reactions under your GitHub name. Opening a prefilled GitHub form can send the title, episode or fact identifier to GitHub before you post. Contributions and reports you submit through GitHub are public. Community notes are licensed under CC BY-SA 4.0. See [GitHub’s privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement).
- Apple handles purchases. Factrack checks purchase status to provide access. The app doesn’t receive your payment card details.

## Service providers

Cloudflare and Apple process data for us to deliver Live facts. We only use providers for this whose terms require them to protect personal data at least as well as this policy and Apple’s App Review Guidelines require. Our email provider handles the messages you send to support.

Services you choose yourself, such as your media server, GitHub or an AI provider, handle data under their own terms. If you use a free Gemini key, Google can use what is sent to improve its products, and people may review it. See [Google’s Gemini API terms](https://ai.google.dev/gemini-api/terms).

## Your own Factrack server

If you run a server, you control its settings, library data, logs, saved facts and backups. The server may write subtitle files alongside your media. Its connections depend on what you configure. For example, enabling file matching with OpenSubtitles can send a file hash and size. A provider you choose for generating facts can receive title information, source material and subtitle text. Check that provider’s privacy policy. If someone else runs the server, ask them about access, retention and deletion.

## Your choices

- Sign out of your media source to remove its sign-in from the app. You can also revoke access with the media provider. Unpair a phone in the app or remove it from your server’s settings.
- Choose **Forget My Key** on Apple TV to remove the provider key and withdraw permission for new requests. This does not erase facts you already made. Manage your saved iCloud data in your Apple Account settings.
- Sign out of GitHub to remove the local vote-sharing token. Reactions and reports already posted remain on GitHub until removed there. Sign out on each connected device if you want to stop posting across devices.
- Requests to external services you choose are subject to their own retention and deletion policies. Contact the provider or server operator for data they control.

## Children

Factrack is for a general audience and isn't directed at children under 13. If you think a child has sent us personal information, a parent or guardian can email [Help@charleschuckcharlie.com](mailto:Help@charleschuckcharlie.com) and we'll delete it.

## Support, privacy and reports

For help, to report objectionable content privately or to ask about access or deletion, email [Help@charleschuckcharlie.com](mailto:Help@charleschuckcharlie.com). We use your email address and what you send to handle your request. We delete support emails within 90 days, or sooner if you ask. Include only what’s needed. Never include passwords, API keys, pairing codes or private server addresses.

[Factrack support](https://charleschuckcharlie.com/factrack/support) and other studio web pages have separate [website privacy information](https://charleschuckcharlie.com/privacy). Changes to this policy will appear here with a new date.
