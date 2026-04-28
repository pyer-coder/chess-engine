import random

# Deterministic hashes for board positions to avoid reliance on randomized Zobrist seeds.
# Dictionary mapping position hashes to lists of UCI move responses.
# This is populated by scripts/generate_book.py
OPENING_BOOK = {
    "w:ff00:42:24:81:8:10:ff000000000000:4200000000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "e2e4",
        "d2d4",
        "g1f3",
        "c2c4"
    ],
    "b:1000ef00:42:24:81:8:10:ff000000000000:4200000000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "e7e5",
        "c7c5",
        "e7e6",
        "c7c6"
    ],
    "b:800f700:42:24:81:8:10:ff000000000000:4200000000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "d7d5",
        "g8f6",
        "e7e6"
    ],
    "w:1000ef00:42:24:81:8:10:ef001000000000:4200000000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "g1f3",
        "b1c3",
        "f1c4"
    ],
    "w:1000ef00:42:24:81:8:10:fb000400000000:4200000000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "g1f3",
        "b1c3"
    ],
    "w:800f700:42:24:81:8:10:f7000800000000:4200000000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "c2c4",
        "g1f3",
        "c1f4"
    ],
    "w:800f700:42:24:81:8:10:ff000000000000:200200000000000:2400000000000000:8100000000000000:800000000000000:1000000000000000": [
        "c2c4",
        "g1f3"
    ]
}
def get_position_hash(gs):
    """
    Produces a unique deterministic string representing piece placement and current turn.
    Format: 'turn:wP_hex:wN_hex:wB_hex:wR_hex:wQ_hex:wK_hex:bP_hex:bN_hex:bB_hex:bR_hex:bQ_hex:bK_hex'
    """
    keys = ['wP', 'wN', 'wB', 'wR', 'wQ', 'wK', 'bP', 'bN', 'bB', 'bR', 'bQ', 'bK']
    return gs.current_turn[0] + ":" + ":".join(f"{gs.bitboards[k]:x}" for k in keys)

def uci_to_move_tuple(gs, uci_str):
    """Converts a UCI string like 'e2e4' to ((start, end), piece_type)."""
    start_file = ord(uci_str[0]) - ord('a')
    start_rank = int(uci_str[1]) - 1
    end_file = ord(uci_str[2]) - ord('a')
    end_rank = int(uci_str[3]) - 1
    
    start_sq = start_rank * 8 + start_file
    end_sq = end_rank * 8 + end_file
    
    # Find piece type at start_sq
    p_type = None
    for k, v in gs.bitboards.items():
        if len(k) == 2 and (v & (1 << start_sq)):
            p_type = k
            break
            
    if p_type:
        return (start_sq, end_sq), p_type
    return None

def get_book_move(gs):
    """
    Checks if the current position exists in the opening book.
    Returns (move_tuple, piece_type) or None.
    """
    pos_hash = get_position_hash(gs)
    if pos_hash in OPENING_BOOK:
        choices = OPENING_BOOK[pos_hash]
        if choices:
            uci_move = random.choice(choices)
            return uci_to_move_tuple(gs, uci_move)
    return None
