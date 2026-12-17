# OpenSubtitles setup

The app can download a missing subtitle and keep it only if it matches the speech. It is off until these steps are done.

## Once per copy of the app: the app's key (developer)

OpenSubtitles requires one API key per application, and bans apps that ask each user to create one. So the key belongs to whoever builds the app and is not on the Settings page.

1. Create a free account at https://www.opensubtitles.com and confirm the email.
2. In your profile there, open **API consumers** and create a consumer named after the app. Copy its key.
3. In the `backend` folder run:

   ```powershell
   .\.venv\Scripts\python.exe -m mediaopt set-opensubtitles-key
   ```

   Paste the key. It is not shown, and is saved in Windows Credential Manager. The environment variable `MEDIAOPT_OPENSUBTITLES_API_KEY` works too and takes priority.

To put the key in the setup file, save it as the only line of `packaging/opensubtitles.key` and build the setup. Git ignores `*.key` files, so it is not uploaded, and the build says whether a key was included. People who install the app then enter only their username and password. The app looks for a key in this order: the environment variable, Credential Manager, the built-in file. A key inside a program can be read by anyone who takes the program apart, so never use one that gives access to anything else.

Before releasing the app to other people, tell OpenSubtitles about it as their documentation asks.

## Account

1. In the app open **Settings**, enter the OpenSubtitles.com username and password, and choose **Save account**.
2. Choose **Check account**. This signs in and shows the downloads left today; it uses none.
3. On **Libraries**, turn on *Download missing subtitles from OpenSubtitles* and pick the languages.

Credential Manager is per Windows account, so the key and login must be saved by the account that runs the app.

## Limits

* The documentation gives a basic account 20 downloads a day, reset at midnight UTC. The app reads the real number from the site and stops at zero.
* *Most downloads to try per title* (default 3) limits how many one video may use. Downloaded files are kept in the data folder under `cache/opensubtitles`, so trying again does not use more.
* The site has no hashes for files of 9 GB or more. Large 4K files are found by ID or title instead, so more candidates may be needed.
* AI and machine translations are skipped, as are versions for the hard of hearing unless the library allows them.

## Terms

From the [terms for integrators](https://opensubtitles.stoplight.io/docs/opensubtitles-api/f43c0749230b3-terms-of-use-for-integrators), dated 13 October 2026 and read on 2026-12-15:

* Fetching subtitles automatically for one signed-in user's own library, on that user's quota, is allowed, and so is keeping the files there.
* Apps on a free key must show "Subtitles provided by OpenSubtitles.com" with a link. The Settings and Subtitles pages do.
* Bulk downloading, mirroring, reselling and working around the quota are not allowed.
* API access is not a licence to the subtitles themselves; their authors keep their rights.
