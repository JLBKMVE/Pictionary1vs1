import io
import time
import uuid
from typing import Optional

import numpy as np
import streamlit as st
from PIL import Image
from streamlit_drawable_canvas import st_canvas

from game_server import GameServer


st.set_page_config(page_title="Pictionary 1v1", page_icon="🎨", layout="wide")


@st.cache_resource(show_spinner=False)
def get_server() -> GameServer:
    return GameServer()


def ensure_identity() -> None:
    if "user_id" not in st.session_state:
        st.session_state.user_id = str(uuid.uuid4())
    if "player_name" not in st.session_state:
        st.session_state.player_name = ""
    if "room_code" not in st.session_state:
        st.session_state.room_code = None
    if "player_id" not in st.session_state:
        st.session_state.player_id = None
    if "last_canvas_hash" not in st.session_state:
        st.session_state.last_canvas_hash = None


def app_css() -> None:
    st.markdown(
        """
        <style>
        .title { font-size: 2.2rem; font-weight: 700; margin-bottom: 0.25rem; }
        .subtitle { color: #6b7280; margin-bottom: 1rem; }
        .room-code { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace; font-size: 1.5rem; background: #111827; color: #FCD34D; padding: 6px 10px; border-radius: 8px; display: inline-block; }
        .panel { background: #0b1220; border: 1px solid #1f2937; border-radius: 12px; padding: 16px; }
        .good { color: #10b981; }
        .warn { color: #f59e0b; }
        .bad { color: #ef4444; }
        .word { font-size: 1.4rem; font-weight: 700; background: #111827; padding: 4px 10px; border-radius: 8px; display: inline-block; }
        .chatbox { background: #0b1220; border: 1px solid #1f2937; border-radius: 12px; padding: 10px; max-height: 320px; overflow-y: auto; }
        .chatmsg { margin: 4px 0; }
        .chatname { color: #93c5fd; font-weight: 600; margin-right: 6px; }
        .score { font-size: 1.2rem; }
        .drawer-tag { color: #F59E0B; margin-left: 6px; }
        .timer { font-weight: 700; }
        .small { color: #9ca3af; font-size: 0.9rem; }
        .footer { color: #6b7280; font-size: 0.85rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def navbar() -> None:
    st.markdown("<div class='title'>🎨 Pictionary 1v1</div>", unsafe_allow_html=True)
    st.markdown("<div class='subtitle'>Create a lobby, invite a friend, draw & guess in real time.</div>", unsafe_allow_html=True)


def lobby_ui(server: GameServer) -> None:
    ensure_identity()

    name_col, _ = st.columns([2, 3])
    with name_col:
        st.session_state.player_name = st.text_input("Display name", value=st.session_state.player_name, max_chars=24, placeholder="Your name")

    st.divider()
    create_col, join_col = st.columns(2)

    with create_col:
        st.subheader("Create a match")
        disabled = not bool(st.session_state.player_name.strip())
        if st.button("Create room", disabled=disabled, type="primary"):
            code, player_id = server.create_room(st.session_state.player_name.strip())
            st.session_state.room_code = code
            st.session_state.player_id = player_id
            try:
                st.query_params["room"] = code
            except Exception:
                pass
            st.rerun()
        st.markdown("- You will be the host and draw the first round.")

    with join_col:
        st.subheader("Join by code")
        code = st.text_input("Room code", max_chars=8, placeholder="ABCDE").upper().strip()
        disabled = not (st.session_state.player_name.strip() and code)
        if st.button("Join room", disabled=disabled):
            ok, player_id, err = server.join_room(code, st.session_state.player_name.strip())
            if not ok:
                st.error(err)
            else:
                st.session_state.room_code = code
                st.session_state.player_id = player_id
                try:
                    st.query_params["room"] = code
                except Exception:
                    pass
                st.rerun()

    st.divider()
    st.subheader("Public lobby")
    rooms = server.list_waiting_rooms()
    if not rooms:
        st.markdown("<span class='small'>No open rooms yet. Create one and share the code!</span>", unsafe_allow_html=True)
    else:
        for r in rooms:
            cols = st.columns([2, 2, 1])
            cols[0].markdown(f"Host: **{r['host']}**")
            cols[1].markdown(f"Code: <span class='room-code'>{r['code']}</span>", unsafe_allow_html=True)
            join_disabled = not bool(st.session_state.player_name.strip())
            if cols[2].button("Join", key=f"join_{r['code']}", disabled=join_disabled):
                ok, player_id, err = server.join_room(r["code"], st.session_state.player_name.strip())
                if not ok:
                    st.error(err)
                else:
                    st.session_state.room_code = r["code"]
                    st.session_state.player_id = player_id
                    try:
                        st.query_params["room"] = r["code"]
                    except Exception:
                        pass
                    st.rerun()

    st.caption("This app stores game state in memory for simplicity.")


def lobby_room_ui(server: GameServer, snapshot: dict) -> None:
    host_id = None
    for pid, pdata in snapshot["players"].items():
        if pdata.get("is_host"):
            host_id = pid
            break

    you_are_host = host_id == st.session_state.player_id

    st.markdown(
        f"Room code: <span class='room-code'>{snapshot['code']}</span>", unsafe_allow_html=True
    )

    st.write("")
    left, right = st.columns([2, 1])

    with left:
        st.markdown("### Players")
        for pid, pdata in snapshot["players"].items():
            suffix = " (you)" if pid == st.session_state.player_id else ""
            st.markdown(f"- **{pdata['name']}**{suffix}")

    with right:
        st.markdown("### Game settings")
        rounds = st.number_input("Rounds", min_value=1, max_value=20, value=5)
        seconds = st.number_input("Seconds per round", min_value=15, max_value=300, value=90)
        can_start = you_are_host and len(snapshot["players"]) == 2
        if st.button("Start game", disabled=not can_start, type="primary"):
            ok, msg = server.start_game(snapshot["code"], st.session_state.player_id, int(rounds), int(seconds))
            if not ok:
                st.error(msg)
            else:
                st.success("Game started!")
                st.rerun()

    st.write("")
    cols = st.columns([1, 1])
    with cols[0]:
        if st.button("Leave room"):
            server.leave_room(snapshot["code"], st.session_state.player_id)
            st.session_state.room_code = None
            st.session_state.player_id = None
            try:
                st.query_params.clear()
            except Exception:
                pass
            st.rerun()
    with cols[1]:
        st.button("Refresh")


def score_header(snapshot: dict) -> None:
    players = snapshot["players"]
    sb = snapshot["scoreboard"]
    drawer_id = snapshot.get("drawer_id")
    cols = st.columns(len(players))
    for i, pid in enumerate(players.keys()):
        name = players[pid]["name"]
        score = sb.get(pid, 0)
        drawer = " ✏️" if pid == drawer_id else ""
        cols[i].markdown(f"<div class='score'><strong>{name}</strong>{drawer}: {score}</div>", unsafe_allow_html=True)


def timer_bar(snapshot: dict) -> None:
    if snapshot["status"] != "in_progress":
        return
    remaining = snapshot["time_remaining"]
    total = snapshot["round_seconds"]
    progress = max(0.0, min(1.0, remaining / total)) if total else 0.0
    st.progress(progress, text=f"Time left: {remaining}s")


def chat_ui(server: GameServer, snapshot: dict, disabled_input: bool) -> None:
    st.markdown("### Chat / Guesses")
    with st.container():
        st.markdown("<div class='chatbox'>", unsafe_allow_html=True)
        for msg in snapshot["chat"]:
            mine = msg["sender_id"] == st.session_state.player_id
            who = "You" if mine else msg["sender_name"]
            st.markdown(
                f"<div class='chatmsg'><span class='chatname'>{who}:</span> {msg['text']}</div>",
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)

    if not disabled_input:
        with st.form("guess_form", clear_on_submit=True):
            guess = st.text_input("Type your guess and press Enter", max_chars=64)
            submitted = st.form_submit_button("Send")
            if submitted and guess.strip():
                server.submit_chat(snapshot["code"], st.session_state.player_id, guess)
                st.rerun()
    else:
        st.caption("Drawer chat disabled during round.")


def drawer_canvas(server: GameServer, snapshot: dict) -> None:
    st.markdown("### Your word")
    st.markdown(f"<span class='word'>{snapshot['word']}</span>", unsafe_allow_html=True)

    st.write("")
    left, right = st.columns([4, 1])

    with right:
        stroke_color = st.color_picker("Brush color", value="#F59E0B")
        stroke_width = st.slider("Brush size", 2, 40, 12)
        background_color = st.color_picker("Canvas color", value="#0b1220")
        clear_now = st.button("Clear canvas")
        if clear_now:
            server.clear_canvas(snapshot["code"], st.session_state.player_id)
            st.session_state.last_canvas_hash = None
            st.rerun()

    with left:
        canvas_result = st_canvas(
            fill_color="rgba(0, 0, 0, 0)",
            stroke_width=stroke_width,
            stroke_color=stroke_color,
            background_color=background_color,
            height=520,
            width=900,
            drawing_mode="freedraw",
            key="canvas",
            update_streamlit=True,
            display_toolbar=True,
        )

        if canvas_result.image_data is not None and snapshot["status"] == "in_progress":
            arr = np.array(canvas_result.image_data, dtype=np.uint8)
            img = Image.fromarray(arr, mode="RGBA")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            image_bytes = buf.getvalue()
            h = hash(image_bytes)
            if h != st.session_state.last_canvas_hash:
                server.update_canvas(snapshot["code"], st.session_state.player_id, image_bytes)
                st.session_state.last_canvas_hash = h


def guesser_view(snapshot: dict) -> None:
    st.markdown("### Drawing")
    if snapshot.get("canvas_image_bytes"):
        st.image(snapshot["canvas_image_bytes"], use_column_width=True)
    else:
        st.info("Waiting for drawing...")


def game_ui(server: GameServer, snapshot: dict) -> None:
    # Header
    rounds_total = snapshot["rounds_total"]
    if snapshot["status"] == "in_progress":
        current_round_display = snapshot["round_index"] + 1
    else:
        current_round_display = max(0, snapshot["round_index"])  # completed rounds
    st.markdown(f"**Round {current_round_display}/{rounds_total}**")
    score_header(snapshot)
    if snapshot["status"] == "in_progress":
        timer_bar(snapshot)

    drawer_id = snapshot.get("drawer_id")
    you_draw = drawer_id == st.session_state.player_id

    if snapshot["status"] == "in_progress":
        left, right = st.columns([3, 2])
        with left:
            if you_draw:
                drawer_canvas(server, snapshot)
            else:
                guesser_view(snapshot)
        with right:
            chat_ui(server, snapshot, disabled_input=you_draw)

        # Check timeout server-side
        server.force_timeout_check(snapshot["code"])

    elif snapshot["status"] == "round_end":
        word = snapshot.get("word", "")
        reason = snapshot.get("round_end_reason")
        if reason == "guessed":
            pid = snapshot.get("last_correct_guesser_id")
            name = snapshot["players"].get(pid, {}).get("name", "") if pid else ""
            st.success(f"Correct! {name} guessed the word: {word}")
        elif reason == "timeout":
            st.warning(f"Time's up! The word was: {word}")
        else:
            st.info(f"Round over. Word: {word}")
        st.caption("Next round starts in a moment...")
        server.maybe_advance_round(snapshot["code"])  # auto-advance after delay

    elif snapshot["status"] == "finished":
        st.balloons()
        st.success("Game finished!")
        # Determine winner(s)
        sb = snapshot["scoreboard"]
        if sb:
            max_score = max(sb.values())
            winners = [snapshot["players"][pid]["name"] for pid, sc in sb.items() if sc == max_score]
            st.markdown(f"**Winner:** {', '.join(winners)} with {max_score} points")

        host_id = None
        for pid, pdata in snapshot["players"].items():
            if pdata.get("is_host"):
                host_id = pid
                break
        you_are_host = host_id == st.session_state.player_id

        cols = st.columns([1, 1])
        if you_are_host:
            with cols[0]:
                if st.button("Play again (same players)"):
                    # Restart with default config
                    ok, msg = server.start_game(snapshot["code"], st.session_state.player_id, snapshot["rounds_total"], snapshot["round_seconds"])
                    if not ok:
                        st.error(msg)
                    else:
                        st.rerun()
        with cols[1]:
            if st.button("Leave game"):
                server.leave_room(snapshot["code"], st.session_state.player_id)
                st.session_state.room_code = None
                st.session_state.player_id = None
                try:
                    st.query_params.clear()
                except Exception:
                    pass
                st.rerun()


def room_ui(server: GameServer) -> None:
    ensure_identity()

    code = st.session_state.room_code
    if not code:
        lobby_ui(server)
        return

    snapshot = server.get_room_snapshot(code, viewer_player_id=st.session_state.player_id)
    if not snapshot:
        st.error("Room not found or has been closed.")
        if st.button("Back to lobby"):
            st.session_state.room_code = None
            st.session_state.player_id = None
            try:
                st.query_params.clear()
            except Exception:
                pass
            st.rerun()
        return

    if snapshot["status"] == "waiting":
        lobby_room_ui(server, snapshot)
    else:
        game_ui(server, snapshot)

    # Auto-refresh UI for realtime (simple poll)
    # Refresh when in waiting/in_progress/round_end states
    if snapshot["status"] in ("waiting", "in_progress", "round_end"):
        # Short sleep to avoid hot loop; user interactions will interrupt reruns
        time.sleep(0.9)
        st.rerun()


if __name__ == "__main__":
    app_css()
    navbar()
    ensure_identity()

    # If URL contains ?room=, attempt to restore
    try:
        room_param = None
        room_param = st.query_params.get("room")
        if room_param and not st.session_state.get("room_code"):
            st.session_state.room_code = room_param
    except Exception:
        pass

    server = get_server()

    # Main router
    if st.session_state.room_code:
        room_ui(server)
    else:
        lobby_ui(server)