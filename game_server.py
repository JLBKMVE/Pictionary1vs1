from __future__ import annotations

import io
import random
import re
import string
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from PIL import Image
from word_list import WORDS


@dataclass
class ChatMessage:
    sender_id: str
    sender_name: str
    text: str
    timestamp: float


@dataclass
class Player:
    player_id: str
    name: str
    is_host: bool = False


@dataclass
class Room:
    code: str
    players: Dict[str, Player] = field(default_factory=dict)
    status: str = "waiting"  # waiting, in_progress, round_end, finished
    rounds_total: int = 5
    round_seconds: int = 90
    current_round_index: int = 0  # 0-based, incremented at end-of-round
    drawer_id: Optional[str] = None
    word: Optional[str] = None
    used_words: set[str] = field(default_factory=set)
    chat: List[ChatMessage] = field(default_factory=list)
    scoreboard: Dict[str, int] = field(default_factory=dict)

    canvas_image_bytes: Optional[bytes] = None
    canvas_updated_at: float = 0.0

    round_started_at: float = 0.0
    round_ended_at: float = 0.0
    round_end_reason: Optional[str] = None  # guessed | timeout | player_left
    last_correct_guesser_id: Optional[str] = None

    created_at: float = field(default_factory=time.time)


class GameServer:
    def __init__(self) -> None:
        self._rooms: Dict[str, Room] = {}
        self._lock = threading.RLock()

    def _generate_code(self) -> str:
        while True:
            code = "".join(random.choices(string.ascii_uppercase + string.digits, k=5))
            if code not in self._rooms:
                return code

    def _generate_player_id(self) -> str:
        return "".join(random.choices(string.ascii_lowercase + string.digits, k=12))

    # Lobby management
    def list_waiting_rooms(self) -> List[Dict[str, str]]:
        with self._lock:
            result = []
            for room in self._rooms.values():
                if room.status == "waiting" and len(room.players) == 1:
                    host = next(iter(room.players.values()))
                    result.append({
                        "code": room.code,
                        "host": host.name,
                        "created_at": str(int(room.created_at))
                    })
            return result

    def create_room(self, host_name: str) -> Tuple[str, str]:
        with self._lock:
            code = self._generate_code()
            player_id = self._generate_player_id()
            room = Room(code=code)
            host = Player(player_id=player_id, name=host_name, is_host=True)
            room.players[player_id] = host
            room.scoreboard[player_id] = 0
            self._rooms[code] = room
            return code, player_id

    def join_room(self, code: str, name: str) -> Tuple[bool, Optional[str], Optional[str]]:
        with self._lock:
            room = self._rooms.get(code)
            if room is None:
                return False, None, "Room not found."
            if len(room.players) >= 2:
                return False, None, "Room is full."
            player_id = self._generate_player_id()
            room.players[player_id] = Player(player_id=player_id, name=name, is_host=False)
            room.scoreboard[player_id] = 0
            return True, player_id, None

    def leave_room(self, code: str, player_id: str) -> None:
        with self._lock:
            room = self._rooms.get(code)
            if not room:
                return
            if player_id in room.players:
                del room.players[player_id]
                room.scoreboard.pop(player_id, None)
            if len(room.players) == 0:
                # Remove empty room
                self._rooms.pop(code, None)
                return
            # If game was running, end it
            if room.status in ("in_progress", "round_end"):
                room.status = "finished"
                room.round_end_reason = "player_left"
                room.round_ended_at = time.time()

    # Game flow
    def start_game(self, code: str, player_id: str, rounds_total: int, round_seconds: int) -> Tuple[bool, str]:
        with self._lock:
            room = self._rooms.get(code)
            if not room:
                return False, "Room not found."
            player = room.players.get(player_id)
            if not player or not player.is_host:
                return False, "Only the host can start the game."
            if len(room.players) != 2:
                return False, "Need exactly two players to start."

            room.rounds_total = max(1, int(rounds_total))
            room.round_seconds = max(15, int(round_seconds))
            room.current_round_index = 0

            # Host draws first
            room.drawer_id = player_id
            self._start_round_locked(room)
            return True, "Game started."

    def _pick_word(self, room: Room) -> str:
        candidates = [w for w in WORDS if w not in room.used_words]
        if not candidates:
            room.used_words.clear()
            candidates = WORDS[:]
        word = random.choice(candidates)
        room.used_words.add(word)
        return word

    def _start_round_locked(self, room: Room) -> None:
        room.status = "in_progress"
        room.word = self._pick_word(room)
        room.canvas_image_bytes = None
        room.canvas_updated_at = 0.0
        room.chat.clear()
        room.round_started_at = time.time()
        room.round_ended_at = 0.0
        room.round_end_reason = None
        room.last_correct_guesser_id = None

    def _end_round_locked(self, room: Room, reason: str, correct_guesser_id: Optional[str] = None) -> None:
        room.status = "round_end"
        room.round_ended_at = time.time()
        room.round_end_reason = reason
        room.last_correct_guesser_id = correct_guesser_id
        # Increment round index immediately so UI shows the completed round number
        room.current_round_index += 1
        if correct_guesser_id:
            # Award 1 point to guesser and 1 point to drawer
            room.scoreboard[correct_guesser_id] = room.scoreboard.get(correct_guesser_id, 0) + 1
            if room.drawer_id:
                room.scoreboard[room.drawer_id] = room.scoreboard.get(room.drawer_id, 0) + 1

    def maybe_advance_round(self, code: str) -> None:
        with self._lock:
            room = self._rooms.get(code)
            if not room:
                return
            if room.status == "round_end" and (time.time() - room.round_ended_at) >= 3.0:
                if room.current_round_index >= room.rounds_total:
                    room.status = "finished"
                    return
                # Alternate drawer
                if len(room.players) == 2 and room.drawer_id in room.players:
                    other_id = [pid for pid in room.players if pid != room.drawer_id][0]
                    room.drawer_id = other_id
                self._start_round_locked(room)

    def force_timeout_check(self, code: str) -> None:
        with self._lock:
            room = self._rooms.get(code)
            if not room:
                return
            if room.status == "in_progress":
                if (time.time() - room.round_started_at) >= room.round_seconds:
                    self._end_round_locked(room, reason="timeout")

    def update_canvas(self, code: str, player_id: str, image_bytes: bytes) -> None:
        with self._lock:
            room = self._rooms.get(code)
            if not room or room.status != "in_progress":
                return
            if player_id != room.drawer_id:
                return
            room.canvas_image_bytes = image_bytes
            room.canvas_updated_at = time.time()

    def clear_canvas(self, code: str, player_id: str) -> None:
        with self._lock:
            room = self._rooms.get(code)
            if not room or player_id != room.drawer_id:
                return
            room.canvas_image_bytes = None
            room.canvas_updated_at = time.time()

    def submit_chat(self, code: str, player_id: str, text: str) -> Tuple[bool, Optional[str]]:
        text = text.strip()
        if not text:
            return False, "Empty message."
        with self._lock:
            room = self._rooms.get(code)
            if not room:
                return False, "Room not found."
            player = room.players.get(player_id)
            if not player:
                return False, "Player not in room."

            now = time.time()
            room.chat.append(ChatMessage(sender_id=player_id, sender_name=player.name, text=text, timestamp=now))

            # If guess correct and it's the guesser
            if room.status == "in_progress" and room.word:
                if player_id != room.drawer_id:
                    if self._is_correct_guess(room.word, text):
                        self._end_round_locked(room, reason="guessed", correct_guesser_id=player_id)
            return True, None

    def _is_correct_guess(self, secret: str, guess: str) -> bool:
        def normalize(s: str) -> str:
            s = s.lower()
            s = re.sub(r"[^a-z0-9\s]", "", s)
            s = re.sub(r"\s+", " ", s).strip()
            return s

        ns = normalize(secret)
        ng = normalize(guess)
        if ns == ng:
            return True
        # Allow guesses like "it's a cat" to match
        pattern = r"\b" + re.escape(ns) + r"\b"
        return re.search(pattern, ng) is not None

    def get_room_snapshot(self, code: str, viewer_player_id: Optional[str] = None) -> Optional[Dict]:
        with self._lock:
            room = self._rooms.get(code)
            if not room:
                return None
            now = time.time()
            time_remaining = 0
            if room.status == "in_progress":
                time_remaining = max(0, int(room.round_seconds - (now - room.round_started_at)))

            # Decide whether to reveal the secret word
            if room.status == "in_progress":
                reveal_word = room.word if viewer_player_id and viewer_player_id == room.drawer_id else None
            else:
                reveal_word = room.word

            snapshot = {
                "code": room.code,
                "status": room.status,
                "rounds_total": room.rounds_total,
                "round_index": room.current_round_index,  # 0-based index of completed rounds
                "round_seconds": room.round_seconds,
                "round_started_at": room.round_started_at,
                "time_remaining": time_remaining,
                "player_ids": list(room.players.keys()),
                "players": {pid: {"name": p.name, "is_host": p.is_host} for pid, p in room.players.items()},
                "drawer_id": room.drawer_id,
                "word": reveal_word,
                "canvas_image_bytes": room.canvas_image_bytes,
                "chat": [
                    {
                        "sender_id": m.sender_id,
                        "sender_name": m.sender_name,
                        "text": m.text,
                        "timestamp": m.timestamp,
                    }
                    for m in room.chat[-200:]
                ],
                "scoreboard": dict(room.scoreboard),
                "round_end_reason": room.round_end_reason,
                "last_correct_guesser_id": room.last_correct_guesser_id,
            }
            return snapshot

    # Utility for converting numpy array RGBA to PNG bytes
    @staticmethod
    def rgba_array_to_png_bytes(arr) -> bytes:
        # Expect arr as numpy ndarray height x width x 4
        from numpy import uint8, asarray

        img = Image.fromarray(asarray(arr, dtype=uint8), mode="RGBA")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()