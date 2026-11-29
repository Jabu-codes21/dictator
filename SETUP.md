# Setting up Dictator (for you, the person)

Dictator types what you say. Hold **Right Alt**, speak, let go: your words appear in whatever app you are in, with the
"um"s taken out and your "no wait, I mean" corrections applied. Windows 10 or 11.

Everything runs on your own PC and your own free accounts: nothing goes through the author's servers.
You don't install it by hand. Your AI agent does it, and you only help where a human has to: signing in, copying one
key, saying yes.

## 1. Start

Open your AI agent (Claude Code, Codex, Cursor, or any agent that can run commands on your PC) and say:

> Install Dictator from this repo: https://github.com/Jabu-codes21/dictator (follow INSTALL-FOR-AGENTS.md)

The agent checks Windows and Python, installs what's missing (it asks you once), downloads Dictator, and starts it.
It takes about 10-15 minutes, most of it downloads.

## 2. Dictator checks your PC, you choose

This happens on Dictator's **Setup page**, which opens by itself the first time (later: Settings > Engine > Open
setup). If you prefer, your agent can walk you through the same steps in its chat instead.

It asks one thing (English only, or Hindi/Hinglish too?), then looks at your processor, memory and graphics card,
whether it's a laptop on the charger, and how busy and hot the PC is. Then it **suggests** the way that suits your PC
and why, and shows you all of them. **The choice is yours**: nothing is set up until you pick. Its suggestion, roughly:

- **Strong, cool PC** (and English): **local**, so nothing ever leaves your PC, free, no limits.
- **Light, busy or hot PC, or a laptop on battery**: **Groq online**, so your PC stays cool. Groq rather than
  Cloudflare because it's one key, nothing to install or keep running, and the biggest free allowance.

All the ways:

| | Way | Cost | Speed | What you do | Where your voice goes |
|---|---|---|---|---|---|
| A | Groq, free online | free | ~1 s | make a free Groq account, copy one key | Groq's servers, for transcription |
| B | Your own Cloudflare, free online | free | ~1 s | sign in to your free Cloudflare account, click Allow | your own Cloudflare account |
| C | Local, on your processor | free | a few seconds | nothing | **nowhere: stays on your PC** |
| D | Local, on your graphics card (NVIDIA only) | free | fast | say yes to the caution | **nowhere: stays on your PC** |

- **A (Groq)** is the fewest steps: about 2,000 dictations or 8 hours of talking a day for free.
- **B (Cloudflare)** has the most accurate model for about 15-20 minutes of talking a day, then a lighter one for the
  rest of the day, still free. It takes a few more steps (the agent installs Node.js).
- **C** works offline and on any decent PC; the first use downloads about 650 MB. English and European languages.
- **D, a caution.** Your graphics card does the work on every dictation. It holds 2-3 GB of the card's memory while
  Dictator is loaded, the fan and heat go up for a second or two each time, and it competes with games, video editing,
  renders and other AI tools. If one of those is using the card, dictation slows down or fails. On a laptop it drains
  the battery faster: keep it plugged in. About 3 GB of downloads. Pick it only if you want offline + fast and don't
  game or edit video while dictating.
- **A PC with an ARM processor** (e.g. Snapdragon laptops): only A or B; the local ways are not tested there.

Nobody pays anything, and the agent never asks for a card. If any site asks you for a card, stop and pick C.

## 3. Your part, step by step

**If you picked A (Groq):**
1. Go to https://console.groq.com and sign in (Google, GitHub or email). The Setup page has a button for it.
2. Go to https://console.groq.com/keys, click **Create API Key**, name it Dictator, click **Copy**.
3. On the Setup page: paste it into the key box and click **Save key**, then **Use Groq**. (Doing it with your agent
   instead: tell it "copied" and never paste the key into the chat; it reads the key from your clipboard.)

**If you picked B (Cloudflare):** on the Setup page click **Set up on my Cloudflare** (it installs Node.js first if
needed). A browser tab opens; sign in to Cloudflare (or make a free account) and click **Allow**. Check the account
name it shows is your own. Dictator puts its server there under its own name, then click **Use my Cloudflare**. If the agent says the account has no workers.dev address yet, open https://dash.cloudflare.com, click
Workers & Pages once, accept the free name it offers, and tell the agent.

**C and D:** nothing to do.

Then the agent runs a test clip and opens Notepad, and you try it.

## 4. Using it

- **Dictate:** hold Right Alt, talk, let go. (On a keyboard with AltGr, such as German, French, Polish or UK, the key
  is Right Ctrl, so @, € and accented letters still type. Settings > Shortcuts shows and changes it.)
- **Hands-free:** hold Right Alt, tap Space, let go and keep talking; Right Alt + Enter to finish, Esc to cancel.
- **The bar** at the bottom of the screen shows it's listening. The round **Dictator icon** near the clock (maybe under
  the ^ arrow) has Settings, Pause and Quit. Closing the window doesn't stop Dictator.
- **Words it keeps getting wrong** (names, brands): Settings > Words to spell right, or the dictionary.
- **Change the engine later:** Settings > Engine.

## 5. Your data

- **Everything stays with you.** The text of every dictation is saved only on your PC (`%APPDATA%\dictator`, the Notes
  page), until you delete it. There is no Dictator account, no tracking, no analytics.
- **Recordings are deleted automatically after 24 hours.**
- **Local (C or D): nothing ever leaves your PC.** Not the audio, not the text.
- **Online (A or B):** only the audio of each dictation is sent to the service you picked, to be transcribed, with its
  text for the clean-up, the name of the app you are typing into and your "Words to spell right" list. Dictator does not store it there. For private notes, switch to a local engine in Settings.
- Your keys live only in `%APPDATA%\dictator` on your PC. Never send `groq.env` or `cloud.env` to anyone.

## 6. If something is off

Ask your agent: "Dictator isn't working, check it with INSTALL-FOR-AGENTS.md troubleshooting". Common ones:
nothing typed (click into the app first, check it isn't Paused), mic silent (Windows Settings > Privacy & security >
Microphone > allow desktop apps), "free limit reached" (Groq: wait a minute; if the local model is already on your PC, Dictator uses it meanwhile).
A failed dictation keeps its recording for 24 hours: Notes > **Try again**.

To remove it, ask the agent to uninstall Dictator (the steps are at the end of INSTALL-FOR-AGENTS.md).
