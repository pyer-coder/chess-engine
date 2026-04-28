import random
import time
import chess_engine.engine.process as process


# ---------------------------------------------------------------------------
# Zobrist Hashing
# ---------------------------------------------------------------------------
ZOBRIST_PIECES = {
    p: [random.getrandbits(64) for _ in range(64)]
    for p in ['wP', 'wN', 'wB', 'wR', 'wQ', 'wK',
              'bP', 'bN', 'bB', 'bR', 'bQ', 'bK']
}
ZOBRIST_CASTLING = [random.getrandbits(64) for _ in range(16)]
ZOBRIST_EP       = [random.getrandbits(64) for _ in range(8)]
ZOBRIST_TURN     = random.getrandbits(64)

# Castling right bitmask constants
WK = 1; WQ = 2; BK = 4; BQ = 8

def get_zobrist_hash(gs):
    h = 0
    for p_type, bb in gs.bitboards.items():
        if len(p_type) == 2:
            tmp = bb
            while tmp:
                sq = (tmp & -tmp).bit_length() - 1
                h ^= ZOBRIST_PIECES[p_type][sq]
                tmp &= tmp - 1
    h ^= ZOBRIST_CASTLING[gs.castling_rights]
    if gs.en_passant_sq is not None:
        h ^= ZOBRIST_EP[gs.en_passant_sq % 8]
    if gs.current_turn == 'black':
        h ^= ZOBRIST_TURN
    return h


# ---------------------------------------------------------------------------
# GameState
# ---------------------------------------------------------------------------
class GameState:
    def __init__(self, bitboards, castling_rights=None, en_passant_sq=None):
        self.bitboards      = bitboards
        self.castling_rights = castling_rights if castling_rights is not None else 15
        self.en_passant_sq  = en_passant_sq
        self.current_turn   = 'white'
        self.history        = []          # move undo stack
        self.hash_history   = []          # for repetition detection
        self._update_occupancy()
        self.zobrist_hash   = get_zobrist_hash(self)
        self.hash_history.append(self.zobrist_hash)
        self.halfmove_clock = 0           # 50-move rule

    # ------------------------------------------------------------------
    def make_move(self, move, piece_type):
        start, end = move
        old_hash   = self.zobrist_hash

        snap = {
            'castling':       self.castling_rights,
            'ep_sq':          self.en_passant_sq,
            'captured_piece': None,
            'captured_sq':    None,
            'is_promotion':   False,
            'is_castling':    False,
            'hash':           old_hash,
            'halfmove_clock': self.halfmove_clock,
        }

        start_mask = 1 << start
        end_mask   = 1 << end
        opp_prefix = 'b' if self.current_turn == 'white' else 'w'
        my_prefix  = 'w' if self.current_turn == 'white' else 'b'

        # Remove piece from start square
        self.bitboards[piece_type] &= ~start_mask
        self.zobrist_hash ^= ZOBRIST_PIECES[piece_type][start]

        # --- En-passant capture ---
        if piece_type.endswith('P') and end == self.en_passant_sq:
            cap_sq = end - 8 if self.current_turn == 'white' else end + 8
            snap['captured_piece'] = opp_prefix + 'P'
            snap['captured_sq']    = cap_sq
            self.bitboards[opp_prefix + 'P'] &= ~(1 << cap_sq)
            self.zobrist_hash ^= ZOBRIST_PIECES[opp_prefix + 'P'][cap_sq]
        else:
            # Regular capture
            for key in self.bitboards:
                if len(key) == 2 and key.startswith(opp_prefix):
                    if self.bitboards[key] & end_mask:
                        snap['captured_piece'] = key
                        snap['captured_sq']    = end
                        self.bitboards[key] &= ~end_mask
                        self.zobrist_hash ^= ZOBRIST_PIECES[key][end]
                        # Rook capture revokes castling right
                        if key.endswith('R'):
                            if   end == 0:  self.castling_rights &= ~WQ
                            elif end == 7:  self.castling_rights &= ~WK
                            elif end == 56: self.castling_rights &= ~BQ
                            elif end == 63: self.castling_rights &= ~BK
                        break

        # --- Castling ---
        if piece_type.endswith('K') and abs(end - start) == 2:
            snap['is_castling'] = True
            rook_type = my_prefix + 'R'
            if end > start:                                  # kingside
                rook_start, rook_end = end + 1, end - 1
            else:                                            # queenside
                rook_start, rook_end = end - 2, end + 1
            self.bitboards[rook_type] &= ~(1 << rook_start)
            self.bitboards[rook_type] |=  (1 << rook_end)
            self.zobrist_hash ^= ZOBRIST_PIECES[rook_type][rook_start]
            self.zobrist_hash ^= ZOBRIST_PIECES[rook_type][rook_end]

        # --- Promotion ---
        is_promotion = False
        if piece_type.endswith('P'):
            rank = end // 8
            if (self.current_turn == 'white' and rank == 7) or \
               (self.current_turn == 'black' and rank == 0):
                is_promotion = True
                snap['is_promotion'] = True
                self.bitboards[my_prefix + 'Q'] |= end_mask
                self.zobrist_hash ^= ZOBRIST_PIECES[my_prefix + 'Q'][end]

        if not is_promotion:
            self.bitboards[piece_type] |= end_mask
            self.zobrist_hash ^= ZOBRIST_PIECES[piece_type][end]

        # --- Remove old castling / ep / turn from hash ---
        self.zobrist_hash ^= ZOBRIST_CASTLING[snap['castling']]
        if snap['ep_sq'] is not None:
            self.zobrist_hash ^= ZOBRIST_EP[snap['ep_sq'] % 8]
        self.zobrist_hash ^= ZOBRIST_TURN

        # --- Update castling rights from king/rook movement ---
        if piece_type.endswith('K'):
            if my_prefix == 'w':
                self.castling_rights &= ~(WK | WQ)
            else:
                self.castling_rights &= ~(BK | BQ)
        elif piece_type.endswith('R'):
            if   start == 0:  self.castling_rights &= ~WQ
            elif start == 7:  self.castling_rights &= ~WK
            elif start == 56: self.castling_rights &= ~BQ
            elif start == 63: self.castling_rights &= ~BK

        # --- Update en-passant square ---
        self.en_passant_sq = None
        if piece_type.endswith('P') and abs(end - start) == 16:
            self.en_passant_sq = (start + end) // 2   # exact midpoint

        # --- Add new castling / ep to hash ---
        self.zobrist_hash ^= ZOBRIST_CASTLING[self.castling_rights]
        if self.en_passant_sq is not None:
            self.zobrist_hash ^= ZOBRIST_EP[self.en_passant_sq % 8]

        # --- Halfmove clock (50-move rule) ---
        if piece_type.endswith('P') or snap['captured_piece'] is not None:
            self.halfmove_clock = 0
        else:
            self.halfmove_clock += 1

        self._update_occupancy()
        self.history.append(snap)
        self.hash_history.append(self.zobrist_hash)
        self.current_turn = 'black' if self.current_turn == 'white' else 'white'

    # ------------------------------------------------------------------
    def unmake_move(self, move, piece_type):
        start, end = move
        snap = self.history.pop()
        self.hash_history.pop()

        self.zobrist_hash    = snap['hash']
        self.halfmove_clock  = snap['halfmove_clock']

        start_mask = 1 << start
        end_mask   = 1 << end
        # current_turn has not yet flipped back – we need the mover's prefix
        my_prefix  = 'b' if self.current_turn == 'white' else 'w'

        # Reverse promotion
        if snap['is_promotion']:
            self.bitboards[my_prefix + 'Q'] &= ~end_mask
        else:
            self.bitboards[piece_type] &= ~end_mask

        self.bitboards[piece_type] |= start_mask

        # Reverse castling
        if snap['is_castling']:
            rook_type = my_prefix + 'R'
            if end > start:
                rook_start, rook_end = end + 1, end - 1
            else:
                rook_start, rook_end = end - 2, end + 1
            self.bitboards[rook_type] &= ~(1 << rook_end)
            self.bitboards[rook_type] |=  (1 << rook_start)

        # Restore captured piece
        if snap['captured_piece']:
            self.bitboards[snap['captured_piece']] |= (1 << snap['captured_sq'])

        self.castling_rights = snap['castling']
        self.en_passant_sq   = snap['ep_sq']

        self._update_occupancy()
        self.current_turn = 'black' if self.current_turn == 'white' else 'white'

    # ------------------------------------------------------------------
    def _update_occupancy(self):
        wa = ba = 0
        for k, v in self.bitboards.items():
            if len(k) == 2:
                if   k[0] == 'w': wa |= v
                elif k[0] == 'b': ba |= v
        self.bitboards['white_all'] = wa
        self.bitboards['black_all'] = ba
        self.bitboards['occupied']  = wa | ba

    # ------------------------------------------------------------------
    def make_null_move(self):
        """Skip a turn without moving a piece (null-move pruning helper)."""
        # XOR out old ep and turn
        if self.en_passant_sq is not None:
            self.zobrist_hash ^= ZOBRIST_EP[self.en_passant_sq % 8]
        self.zobrist_hash ^= ZOBRIST_TURN
        self.en_passant_sq = None
        self.current_turn  = 'black' if self.current_turn == 'white' else 'white'

    def unmake_null_move(self, previous_ep_sq):
        self.current_turn  = 'black' if self.current_turn == 'white' else 'white'
        self.en_passant_sq = previous_ep_sq
        self.zobrist_hash  ^= ZOBRIST_TURN
        if self.en_passant_sq is not None:
            self.zobrist_hash ^= ZOBRIST_EP[self.en_passant_sq % 8]

    # ------------------------------------------------------------------
    def is_draw_by_repetition(self):
        """True if current position has appeared 3 times."""
        h = self.zobrist_hash
        return self.hash_history.count(h) >= 3

    def is_draw_by_fifty_moves(self):
        return self.halfmove_clock >= 100   # 100 half-moves = 50 full moves


# ---------------------------------------------------------------------------
# Attack Detection
# ---------------------------------------------------------------------------
def is_square_attacked(gs, square_idx, attacker_color):
    """Return True if square_idx is attacked by attacker_color."""
    r, c    = divmod(square_idx, 8)
    prefix  = 'w' if attacker_color == 'white' else 'b'
    occupied = gs.bitboards['occupied']

    # Knights
    knight_bb = gs.bitboards[prefix + 'N']
    if knight_bb:
        for dr, dc in [(-2,-1),(-2,1),(-1,-2),(-1,2),(1,-2),(1,2),(2,-1),(2,1)]:
            tr, tc = r + dr, c + dc
            if 0 <= tr < 8 and 0 <= tc < 8:
                if knight_bb & (1 << (tr * 8 + tc)):
                    return True

    # King
    king_bb = gs.bitboards[prefix + 'K']
    if king_bb:
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0: continue
                tr, tc = r + dr, c + dc
                if 0 <= tr < 8 and 0 <= tc < 8:
                    if king_bb & (1 << (tr * 8 + tc)):
                        return True

    # Pawns
    pawn_bb = gs.bitboards[prefix + 'P']
    if pawn_bb:
        pawn_dr = -1 if attacker_color == 'white' else 1  # direction attacker's pawn came from
        for dc in (-1, 1):
            tr, tc = r + pawn_dr, c + dc
            if 0 <= tr < 8 and 0 <= tc < 8:
                if pawn_bb & (1 << (tr * 8 + tc)):
                    return True

    # Rooks / Queens (orthogonal)
    rq_bb = gs.bitboards[prefix + 'R'] | gs.bitboards[prefix + 'Q']
    if rq_bb:
        for dr, dc in [(0,1),(0,-1),(1,0),(-1,0)]:
            tr, tc = r + dr, c + dc
            while 0 <= tr < 8 and 0 <= tc < 8:
                sq = tr * 8 + tc
                if rq_bb & (1 << sq):
                    return True
                if occupied & (1 << sq):
                    break
                tr += dr; tc += dc

    # Bishops / Queens (diagonal)
    bq_bb = gs.bitboards[prefix + 'B'] | gs.bitboards[prefix + 'Q']
    if bq_bb:
        for dr, dc in [(1,1),(1,-1),(-1,1),(-1,-1)]:
            tr, tc = r + dr, c + dc
            while 0 <= tr < 8 and 0 <= tc < 8:
                sq = tr * 8 + tc
                if bq_bb & (1 << sq):
                    return True
                if occupied & (1 << sq):
                    break
                tr += dr; tc += dc

    return False


# ---------------------------------------------------------------------------
# Move Generation
# ---------------------------------------------------------------------------
def _king_sq(gs, prefix):
    bb = gs.bitboards[prefix + 'K']
    return (bb & -bb).bit_length() - 1 if bb else -1


def generate_pseudo_legal_moves(gs, color, check_legality=True):
    """Generate all pseudo-legal moves for color. Filters illegal ones if check_legality=True."""
    moves    = []
    prefix   = 'w' if color == 'white' else 'b'
    opp      = 'b' if color == 'white' else 'w'
    friendly = gs.bitboards[prefix + '_all'] if (prefix + '_all') in gs.bitboards \
               else gs.bitboards['white_all'] if color == 'white' else gs.bitboards['black_all']
    # Recompute from current occupancy keys
    friendly = gs.bitboards['white_all'] if color == 'white' else gs.bitboards['black_all']
    enemy    = gs.bitboards['black_all'] if color == 'white' else gs.bitboards['white_all']
    occupied = gs.bitboards['occupied']
    opp_king_bb = gs.bitboards[opp + 'K']

    pawn_dir   = 8  if color == 'white' else -8
    start_rank = 1  if color == 'white' else 6

    for p_key in gs.bitboards:
        if len(p_key) != 2 or p_key[0] != prefix:
            continue
        p_suffix = p_key[1]
        tmp = gs.bitboards[p_key]

        while tmp:
            lsb = tmp & -tmp
            sq  = lsb.bit_length() - 1
            r, c = divmod(sq, 8)
            tmp &= tmp - 1

            # ---- Pawns ----
            if p_suffix == 'P':
                fwd = sq + pawn_dir
                # Single push
                if 0 <= fwd < 64 and not (occupied & (1 << fwd)):
                    moves.append(((sq, fwd), p_key))
                    # Double push
                    if r == start_rank:
                        fwd2 = sq + pawn_dir * 2
                        if not (occupied & (1 << fwd2)):
                            moves.append(((sq, fwd2), p_key))
                # Captures
                for dc in (-1, 1):
                    tc = c + dc
                    if 0 <= tc < 8:
                        target = fwd - (pawn_dir // abs(pawn_dir)) * 0 + dc  # = sq + pawn_dir +/- 1 column
                        # Recalculate properly:
                        target = sq + pawn_dir + (dc - 0)  # sq + dir ± 1 file
                        # Simpler: target rank = (sq+pawn_dir)//8, target file = c+dc
                        tr = (sq + pawn_dir) // 8
                        target = tr * 8 + tc
                        if 0 <= target < 64:
                            is_ep = (target == gs.en_passant_sq)
                            if (enemy & (1 << target) & ~opp_king_bb) or is_ep:
                                moves.append(((sq, target), p_key))

            # ---- Knights ----
            elif p_suffix == 'N':
                for dr, dc in [(-2,-1),(-2,1),(-1,-2),(-1,2),(1,-2),(1,2),(2,-1),(2,1)]:
                    tr, tc = r + dr, c + dc
                    if 0 <= tr < 8 and 0 <= tc < 8:
                        target = tr * 8 + tc
                        if not (friendly & (1 << target)) and not (opp_king_bb & (1 << target)):
                            moves.append(((sq, target), p_key))

            # ---- King ----
            elif p_suffix == 'K':
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0: continue
                        tr, tc = r + dr, c + dc
                        if 0 <= tr < 8 and 0 <= tc < 8:
                            target = tr * 8 + tc
                            if not (friendly & (1 << target)) and not (opp_king_bb & (1 << target)):
                                moves.append(((sq, target), p_key))

                # Castling (only during legality-checked generation)
                if check_legality:
                    opp_color = 'black' if color == 'white' else 'white'
                    if color == 'white' and sq == 4:
                        if (gs.castling_rights & WK) and \
                           not (occupied & ((1 << 5) | (1 << 6))) and \
                           not is_square_attacked(gs, 4, opp_color) and \
                           not is_square_attacked(gs, 5, opp_color) and \
                           not is_square_attacked(gs, 6, opp_color):
                            moves.append(((4, 6), 'wK'))
                        if (gs.castling_rights & WQ) and \
                           not (occupied & ((1 << 1) | (1 << 2) | (1 << 3))) and \
                           not is_square_attacked(gs, 4, opp_color) and \
                           not is_square_attacked(gs, 3, opp_color) and \
                           not is_square_attacked(gs, 2, opp_color):
                            moves.append(((4, 2), 'wK'))
                    elif color == 'black' and sq == 60:
                        if (gs.castling_rights & BK) and \
                           not (occupied & ((1 << 61) | (1 << 62))) and \
                           not is_square_attacked(gs, 60, opp_color) and \
                           not is_square_attacked(gs, 61, opp_color) and \
                           not is_square_attacked(gs, 62, opp_color):
                            moves.append(((60, 62), 'bK'))
                        if (gs.castling_rights & BQ) and \
                           not (occupied & ((1 << 57) | (1 << 58) | (1 << 59))) and \
                           not is_square_attacked(gs, 60, opp_color) and \
                           not is_square_attacked(gs, 59, opp_color) and \
                           not is_square_attacked(gs, 58, opp_color):
                            moves.append(((60, 58), 'bK'))

            # ---- Sliders ----
            else:  # Q, R, B
                dirs = []
                if p_suffix in ('Q', 'R'): dirs += [(0,1),(0,-1),(1,0),(-1,0)]
                if p_suffix in ('Q', 'B'): dirs += [(1,1),(1,-1),(-1,1),(-1,-1)]
                for dr, dc in dirs:
                    tr, tc = r + dr, c + dc
                    while 0 <= tr < 8 and 0 <= tc < 8:
                        target = tr * 8 + tc
                        tmask  = 1 << target
                        if friendly & tmask:
                            break
                        if opp_king_bb & tmask:
                            break
                        moves.append(((sq, target), p_key))
                        if occupied & tmask:
                            break
                        tr += dr; tc += dc

    if not check_legality:
        return moves

    # Filter moves leaving own king in check
    legal    = []
    opp_c    = 'black' if color == 'white' else 'white'
    for move, pt in moves:
        gs.make_move(move, pt)
        king_idx = _king_sq(gs, prefix)
        if king_idx >= 0 and not is_square_attacked(gs, king_idx, opp_c):
            legal.append((move, pt))
        gs.unmake_move(move, pt)
    return legal


# ---------------------------------------------------------------------------
# Move Ordering
# ---------------------------------------------------------------------------
PIECE_VALUES = {'P': 100, 'N': 320, 'B': 330, 'R': 500, 'Q': 900, 'K': 20000}
_MG_VALUES   = {'P': 1,   'N': 3,   'B': 3,   'R': 5,   'Q': 9,   'K': 0}

def _capture_score(gs, end_sq, p_type, opp_prefix):
    """MVV-LVA score for a capture ending on end_sq."""
    for key in gs.bitboards:
        if len(key) == 2 and key[0] == opp_prefix and gs.bitboards[key] & (1 << end_sq):
            return 10 * PIECE_VALUES[key[1]] - PIECE_VALUES[p_type[1]] + 100000
    return 0


def order_moves(moves, gs, tt_move=None, killer1=None, killer2=None, history=None):
    """
    Assign a priority score to each move for better alpha-beta ordering.
    Priority (descending): TT move > winning captures > equal captures >
                           killers > history heuristic > quiet moves > losing captures
    """
    opp_prefix = 'b' if gs.current_turn == 'white' else 'w'

    def score(move_data):
        move, p_type = move_data
        end_sq = move[1]

        if move == tt_move:
            return 2_000_000

        # Captures & en-passant
        is_capture = bool(gs.bitboards['black_all' if gs.current_turn == 'white' else 'white_all'] & (1 << end_sq))
        is_ep      = (p_type[1] == 'P' and end_sq == gs.en_passant_sq)
        if is_capture or is_ep:
            return _capture_score(gs, end_sq, p_type, opp_prefix) if is_capture \
                   else 10 * PIECE_VALUES['P'] - PIECE_VALUES['P'] + 100000

        # Promotion
        if p_type[1] == 'P' and (end_sq // 8 in (0, 7)):
            return 900_000

        # Killer moves
        if move == killer1: return 800_000
        if move == killer2: return 700_000

        # History heuristic
        if history:
            return history.get((gs.current_turn, p_type, end_sq), 0)

        return 0

    moves.sort(key=score, reverse=True)
    return moves


# ---------------------------------------------------------------------------
# Piece-Square Tables  (from white's perspective, index 0 = a1)
# Stored rank-8-first so that sq^56 maps white squares correctly.
# ---------------------------------------------------------------------------
PST = {
    'P': [
         0,  0,  0,  0,  0,  0,  0,  0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
         5,  5, 10, 25, 25, 10,  5,  5,
         0,  0,  0, 20, 20,  0,  0,  0,
         5, -5,-10,  0,  0,-10, -5,  5,
         5, 10, 10,-20,-20, 10, 10,  5,
         0,  0,  0,  0,  0,  0,  0,  0,
    ],
    'N': [
        -50,-40,-30,-30,-30,-30,-40,-50,
        -40,-20,  0,  0,  0,  0,-20,-40,
        -30,  0, 10, 15, 15, 10,  0,-30,
        -30,  5, 15, 20, 20, 15,  5,-30,
        -30,  0, 15, 20, 20, 15,  0,-30,
        -30,  5, 10, 15, 15, 10,  5,-30,
        -40,-20,  0,  5,  5,  0,-20,-40,
        -50,-40,-30,-30,-30,-30,-40,-50,
    ],
    'B': [
        -20,-10,-10,-10,-10,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5, 10, 10,  5,  0,-10,
        -10,  5,  5, 10, 10,  5,  5,-10,
        -10,  0, 10, 10, 10, 10,  0,-10,
        -10, 10, 10, 10, 10, 10, 10,-10,
        -10,  5,  0,  0,  0,  0,  5,-10,
        -20,-10,-10,-10,-10,-10,-10,-20,
    ],
    'R': [
         0,  0,  0,  5,  5,  0,  0,  0,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
         5, 10, 10, 10, 10, 10, 10,  5,
         0,  0,  0,  0,  0,  0,  0,  0,
    ],
    'Q': [
        -20,-10,-10, -5, -5,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5,  5,  5,  5,  0,-10,
         -5,  0,  5,  5,  5,  5,  0, -5,
          0,  0,  5,  5,  5,  5,  0, -5,
        -10,  5,  5,  5,  5,  5,  0,-10,
        -10,  0,  5,  0,  0,  0,  0,-10,
        -20,-10,-10, -5, -5,-10,-10,-20,
    ],
    'K_MG': [
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -20,-30,-30,-40,-40,-30,-30,-20,
        -10,-20,-20,-20,-20,-20,-20,-10,
         20, 20,  0,  0,  0,  0, 20, 20,
         20, 30, 10,  0,  0, 10, 30, 20,
    ],
    'K_EG': [
        -50,-40,-30,-20,-20,-30,-40,-50,
        -30,-20,-10,  0,  0,-10,-20,-30,
        -30,-10, 20, 30, 30, 20,-10,-30,
        -30,-10, 30, 40, 40, 30,-10,-30,
        -30,-10, 30, 40, 40, 30,-10,-30,
        -30,-10, 20, 30, 30, 20,-10,-30,
        -30,-30,  0,  0,  0,  0,-30,-30,
        -50,-30,-30,-30,-30,-30,-30,-50,
    ],
}


def get_game_phase(gs):
    """Return phase in [0, 256]: 256 = full midgame, 0 = endgame."""
    weights = {'N': 1, 'B': 1, 'R': 2, 'Q': 4}
    total   = sum(
        (gs.bitboards['w' + p].bit_count() + gs.bitboards['b' + p].bit_count()) * w
        for p, w in weights.items()
    )
    return min((total * 256) // 24, 256)


def evaluate_board(gs):
    """
    Tapered evaluation: material + PST (midgame/endgame blend).
    Returns score in centipawns from White's perspective.
    Removed the expensive mobility call; mobility is implicitly captured
    by move ordering quality and search depth.
    """
    score = 0
    phase = get_game_phase(gs)

    for color in ('w', 'b'):
        sign = 1 if color == 'w' else -1
        for p in ('P', 'N', 'B', 'R', 'Q', 'K'):
            bb = gs.bitboards.get(color + p, 0)
            tmp = bb
            while tmp:
                sq  = (tmp & -tmp).bit_length() - 1
                tmp &= tmp - 1
                score += PIECE_VALUES[p] * sign
                # For white: flip rank so PST row 0 = rank 8 (queen side) → use sq^56
                # For black: PST row 0 maps naturally to rank 8, so use sq directly
                pst_idx = sq ^ 56 if color == 'w' else sq
                if p == 'K':
                    mg = PST['K_MG'][pst_idx]
                    eg = PST['K_EG'][pst_idx]
                    score += ((mg * phase + eg * (256 - phase)) // 256) * sign
                else:
                    score += PST[p][pst_idx] * sign

        # Bishop pair bonus
        if gs.bitboards[color + 'B'].bit_count() >= 2:
            score += 30 * sign

    # Rook on open/semi-open file bonus
    pawns_w = gs.bitboards.get('wP', 0)
    pawns_b = gs.bitboards.get('bP', 0)
    for file in range(8):
        file_mask = sum(1 << (rank * 8 + file) for rank in range(8))
        open_w = not (pawns_w & file_mask)
        open_b = not (pawns_b & file_mask)
        rooks_w = gs.bitboards.get('wR', 0) & file_mask
        rooks_b = gs.bitboards.get('bR', 0) & file_mask
        if rooks_w:
            score += (10 if open_w else 5 if open_b else 0)
        if rooks_b:
            score -= (10 if open_b else 5 if open_w else 0)

    return score


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
INF        = 10_000_000
MATE_SCORE =    100_000
MAX_TT_SIZE = 1_000_000   # entries

# Global search tables (reset between get_best_move calls when appropriate)
TRANSPOSITION_TABLE: dict = {}
KILLER_MOVES  = [[None, None] for _ in range(128)]
HISTORY_TABLE: dict = {}
NODES_SEARCHED: int = 0


def _is_capture(gs, end_sq):
    opp = gs.bitboards['black_all'] if gs.current_turn == 'white' else gs.bitboards['white_all']
    return bool(opp & (1 << end_sq))


def quiescence_search(gs, alpha, beta, ply=0):
    """
    Search captures (and promotions) until a quiet position.
    Score is from the current mover's perspective.
    """
    global NODES_SEARCHED
    NODES_SEARCHED += 1
    multiplier = 1 if gs.current_turn == 'white' else -1
    stand_pat  = evaluate_board(gs) * multiplier

    if stand_pat >= beta:
        return beta
    if stand_pat > alpha:
        alpha = stand_pat

    # Delta pruning: if best possible gain can't raise alpha, prune
    DELTA = 900  # queen value
    if stand_pat + DELTA < alpha:
        return alpha

    moves    = generate_pseudo_legal_moves(gs, gs.current_turn, check_legality=True)
    opp_mask = gs.bitboards['black_all'] if gs.current_turn == 'white' else gs.bitboards['white_all']
    captures = [
        m for m in moves
        if (opp_mask & (1 << m[0][1])) or m[0][1] == gs.en_passant_sq
        or (m[1][1] == 'P' and m[0][1] // 8 in (0, 7))  # promotions
    ]
    order_moves(captures, gs)

    for move, p_type in captures:
        gs.make_move(move, p_type)
        score = -quiescence_search(gs, -beta, -alpha, ply + 1)
        gs.unmake_move(move, p_type)

        if score >= beta:
            return beta
        if score > alpha:
            alpha = score

    return alpha


def negamax(gs, depth, alpha, beta, ply=0, allow_null=True):
    """
    Negamax with alpha-beta, TT, null-move pruning, LMR, killers, history.
    Returns score from the current mover's perspective.
    """
    global NODES_SEARCHED
    NODES_SEARCHED += 1
    orig_alpha = alpha

    # --- Draw detection ---
    if gs.is_draw_by_repetition() or gs.is_draw_by_fifty_moves():
        return 0

    # --- Transposition table lookup ---
    h       = gs.zobrist_hash
    tt_move = None
    if h in TRANSPOSITION_TABLE:
        entry   = TRANSPOSITION_TABLE[h]
        tt_move = entry.get('move')
        if entry['depth'] >= depth:
            val = entry['value']
            if   entry['type'] == 'exact': return val
            elif entry['type'] == 'lower': alpha = max(alpha, val)
            elif entry['type'] == 'upper': beta  = min(beta,  val)
            if alpha >= beta:
                return val

    # --- Leaf node ---
    if depth <= 0:
        return quiescence_search(gs, alpha, beta, ply)

    # --- Null-move pruning ---
    # Skip if in check, or very little material (avoid zugzwang)
    prefix    = 'w' if gs.current_turn == 'white' else 'b'
    opp_color = 'black' if gs.current_turn == 'white' else 'white'
    king_idx  = _king_sq(gs, prefix)
    in_check  = king_idx >= 0 and is_square_attacked(gs, king_idx, opp_color)

    has_pieces = bool(
        gs.bitboards[prefix + 'N'] | gs.bitboards[prefix + 'B'] |
        gs.bitboards[prefix + 'R'] | gs.bitboards[prefix + 'Q']
    )

    if allow_null and not in_check and has_pieces and depth >= 3:
        R         = 3 if depth >= 6 else 2
        ep_backup = gs.en_passant_sq
        gs.make_null_move()
        null_score = -negamax(gs, depth - 1 - R, -beta, -beta + 1, ply + 1, allow_null=False)
        gs.unmake_null_move(ep_backup)
        if null_score >= beta:
            return beta   # Null-move cutoff

    # --- Generate and order moves ---
    moves = generate_pseudo_legal_moves(gs, gs.current_turn, check_legality=True)

    if not moves:
        if in_check:
            return -MATE_SCORE + ply   # Checkmate (prefer faster mates)
        return 0                       # Stalemate

    k1 = KILLER_MOVES[ply][0] if ply < 128 else None
    k2 = KILLER_MOVES[ply][1] if ply < 128 else None
    order_moves(moves, gs, tt_move=tt_move, killer1=k1, killer2=k2, history=HISTORY_TABLE)

    best_val  = -INF
    best_move = None

    for i, (move, p_type) in enumerate(moves):
        gs.make_move(move, p_type)

        # Check extension: extend by 1 when the move gives check.
        # After make_move, current_turn has flipped to the opponent.
        # So gs.current_turn is now the side that was just moved *against*.
        # Their king is the one that may be in check, attacked by the side that just moved.
        opp_prefix_after  = 'w' if gs.current_turn == 'white' else 'b'
        mover_color_after = 'black' if gs.current_turn == 'white' else 'white'
        new_king_idx  = _king_sq(gs, opp_prefix_after)
        gives_check   = new_king_idx >= 0 and is_square_attacked(gs, new_king_idx, mover_color_after)
        extension = 1 if gives_check else 0

        # Late Move Reductions
        # Apply only to quiet, non-check moves after the first few
        is_quiet = not _is_capture(gs, move[1]) and p_type[1] != 'P'  
        # Note: current_turn has flipped after make_move, so check correctly uses new state
        if depth >= 3 and i >= 4 and is_quiet and not in_check and not gives_check and extension == 0:
            # Reduced search
            val = -negamax(gs, depth - 2, -alpha - 1, -alpha, ply + 1)
            if val > alpha:
                # Re-search at full depth
                val = -negamax(gs, depth - 1 + extension, -beta, -alpha, ply + 1)
        else:
            val = -negamax(gs, depth - 1 + extension, -beta, -alpha, ply + 1)

        gs.unmake_move(move, p_type)

        if val > best_val:
            best_val  = val
            best_move = (move, p_type)

        if val > alpha:
            alpha = val

        if alpha >= beta:
            # Killer move update (quiet moves only)
            if not _is_capture(gs, move[1]) and ply < 128:
                if KILLER_MOVES[ply][0] != move:
                    KILLER_MOVES[ply][1] = KILLER_MOVES[ply][0]
                    KILLER_MOVES[ply][0] = move
            # History heuristic
            hkey = (gs.current_turn, p_type, move[1])
            HISTORY_TABLE[hkey] = HISTORY_TABLE.get(hkey, 0) + depth * depth
            break

    # --- TT store ---
    if len(TRANSPOSITION_TABLE) < MAX_TT_SIZE:
        tt_type = 'exact'
        if   best_val <= orig_alpha: tt_type = 'upper'
        elif best_val >= beta:       tt_type = 'lower'
        TRANSPOSITION_TABLE[h] = {
            'value': best_val,
            'depth': depth,
            'type':  tt_type,
            'move':  best_move[0] if best_move else None,
        }

    return best_val


# ---------------------------------------------------------------------------
# Root Search – Iterative Deepening with Aspiration Windows
# ---------------------------------------------------------------------------
def get_best_move(gs, max_depth, optimal_time=None, max_time=None, time_limit=None):
    """
    Returns (best_move, best_value) where best_move is ((start, end), piece_type).
    Uses a soft TM (optimal_time) and a hard TM (max_time).
    If optimal_time is reached after a depth, search stops.
    If max_time is reached during search, search stops immediately.
    """
    global KILLER_MOVES, HISTORY_TABLE, TRANSPOSITION_TABLE, NODES_SEARCHED

    # Check opening book first
    try:
        import chess_engine.engine.opening_book as opening_book
        book_move = opening_book.get_book_move(gs)
        if book_move:
            print(f"[*] Opening book hit: {book_move}")
            return book_move, 0
    except Exception as e:
        print(f"[*] Opening book error: {e}")

    # Compatibility shim for old single time_limit parameter
    if time_limit is not None:
        if optimal_time is None: optimal_time = time_limit * 0.4
        if max_time is None: max_time = time_limit

    # Reset search tables each call so stale data from a previous position
    # doesn't pollute the new search.
    KILLER_MOVES   = [[None, None] for _ in range(128)]
    HISTORY_TABLE  = {}
    NODES_SEARCHED = 0
    # Keep TT across calls (it holds hashes, still valid for the same game).
    # But enforce the size cap so it doesn't grow forever.
    if len(TRANSPOSITION_TABLE) > MAX_TT_SIZE:
        TRANSPOSITION_TABLE = {}

    start_time = time.time()

    # Seed with a legal move so we always have something to return
    legal_moves = generate_pseudo_legal_moves(gs, gs.current_turn, check_legality=True)
    if not legal_moves:
        return None, 0

    best_move  = legal_moves[0]
    best_value = -INF
    aspiration_delta = 50

    for current_depth in range(1, max_depth + 1):
        elapsed = time.time() - start_time

        # Soft stop: stop if we finished previous depth and are over optimal time
        if optimal_time and elapsed >= optimal_time:
            break

        # Aspiration windows (only from depth 2 onward)
        if current_depth > 1 and abs(best_value) < MATE_SCORE // 2:
            alpha = best_value - aspiration_delta
            beta  = best_value + aspiration_delta
        else:
            alpha = -INF
            beta  =  INF

        # Root move loop for this depth
        legal_moves = generate_pseudo_legal_moves(gs, gs.current_turn, check_legality=True)
        if not legal_moves:
            break

        # Put previous best move first for better pruning
        if best_move:
            legal_moves.sort(key=lambda m: m == best_move, reverse=True)
        order_moves(legal_moves, gs, tt_move=best_move[0] if best_move else None)

        while True:   # aspiration retry loop
            depth_best_move  = legal_moves[0]
            depth_best_value = -INF
            current_alpha    = alpha
            best_move_changes = 0

            for idx, (move, p_type) in enumerate(legal_moves):
                # Hard stop: check during the move loop
                if max_time and (time.time() - start_time) >= max_time:
                    return best_move, best_value

                # Live progress heartbeat (overwrites same line)
                try:
                    mv_str = process.translate_move(move)
                except Exception:
                    mv_str = str(move)
                
                '''
                if current_depth >= 2:
                    print(
                        f"  -> Depth {current_depth} | Analyzing {p_type} {mv_str} "
                        f"({idx + 1}/{len(legal_moves)}) | Nodes: {NODES_SEARCHED} | Time: {time.time()-start_time:.2f}s",
                        end='\r', flush=True
                    )
                '''

                gs.make_move(move, p_type)
                val = -negamax(gs, current_depth - 1, -beta, -current_alpha, ply=1)
                gs.unmake_move(move, p_type)

                if val > depth_best_value:
                    if depth_best_move != (move, p_type):
                        best_move_changes += 1
                    depth_best_value = val
                    depth_best_move  = (move, p_type)

                if val > current_alpha:
                    current_alpha = val

                if current_alpha >= beta:
                    break

            # Check if we need to widen the aspiration window
            if depth_best_value <= alpha:
                alpha -= aspiration_delta
                aspiration_delta *= 2
                if max_time and (time.time() - start_time) >= max_time:
                    return best_move, best_value
                continue
            elif depth_best_value >= beta:
                beta += aspiration_delta
                aspiration_delta *= 2
                if max_time and (time.time() - start_time) >= max_time:
                    return best_move, best_value
                continue
            else:
                break

        # Stability tracking: if best move changed frequently AND we are nearing the 
        # time limit, increase optimal time to allow further exploration.
        if best_move_changes > 0 and optimal_time and max_time and elapsed >= optimal_time * 0.6:
            # Shift optimal time towards max time if unstable
            old_opt = optimal_time
            optimal_time = min(max_time, optimal_time + (max_time - optimal_time) * 0.5)
            if optimal_time > old_opt:
                print(f"\n[*] Instability detected at depth {current_depth} ({best_move_changes} changes). "
                      f"Near optimal limit ({elapsed:.2f}s / {old_opt:.2f}s). "
                      f"Extended: {optimal_time:.2f}s")


        # Commit depth result
        best_move  = depth_best_move
        best_value = depth_best_value
        aspiration_delta = 50

        elapsed = time.time() - start_time
        try:
            import chess_engine.engine.process as process
            move_str = process.translate_move(best_move[0])
        except Exception:
            move_str = str(best_move[0])

        print(f"Depth {current_depth} | {elapsed:.2f}s | "
              f"{best_move[1]} {move_str} | score {best_value} | nodes {NODES_SEARCHED}")

    return best_move, best_value    