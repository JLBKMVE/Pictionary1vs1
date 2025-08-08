# Pictionary 1v1 Online (Streamlit)

A simple 1v1 Pictionary game you can host with Streamlit. Create or join a lobby, draw on a beautiful canvas, guess via chat, play multiple rounds, and see the winner at the end.

## Features
- 1v1 lobby and matchmaking (public lobby list + room code)
- Drawer uses a smooth canvas with color and brush size controls
- Guesser sees the drawing live and guesses through chat
- Rounds with timer and alternating roles
- Scoring and final winner screen
- Works out-of-the-box with Streamlit (in-memory server)

## Quick Start

1. Create a virtual environment (recommended)
   - Windows (PowerShell):
     ```powershell
     py -m venv .venv
     .venv\Scripts\Activate.ps1
     ```
   - macOS/Linux:
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

2. Install dependencies
   ```bash
   pip install -r requirements.txt
   ```

3. Run the app
   ```bash
   streamlit run streamlit_app.py
   ```

4. Open the auto-launched browser tab. Share the app URL and room code with your opponent.

## Deploying
- Streamlit Community Cloud: push this repo and set the app entrypoint to `streamlit_app.py`.
- Any environment that can run Streamlit will work. This app uses an in-process memory server (no external DB).

## Notes
- All state is in-memory. On app restart, lobbies/games reset.
- If you scale to multiple replicas, use a shared backend (Redis/WebSocket server) instead of the included in-process server.

## Acknowledgments
- Drawing canvas via `streamlit-drawable-canvas`