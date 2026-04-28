#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <iostream>
#include <vector>
#include <unordered_map>
#include <chrono>
#include <algorithm>
#include <cstdint>
#include <string>
#include <random>
#include <optional>
#include <numeric>
#include <map>
#include <tuple>

namespace py = pybind11;

#ifdef _MSC_VER
#include <intrin.h>
#define __builtin_popcountll __popcnt64
static inline int __builtin_ctzll(unsigned __int64 mask) {
    unsigned long where;
    if (_BitScanForward64(&where, mask)) return (int)where;
    return 64;
}
#endif

// ---------------------------------------------------------------------------
// Constants & Types
// ---------------------------------------------------------------------------
typedef uint64_t Bitboard;
enum Color { WHITE, BLACK };
enum PieceType { PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING };

const int WK = 1, WQ = 2, BK = 4, BQ = 8;

// Zobrist Hashing
struct Zobrist {
    uint64_t pieces[12][64];
    uint64_t castling[16];
    uint64_t ep[8];
    uint64_t turn;

    Zobrist() {
        std::mt19937_64 rng(42); // Seeded for consistency within this module
        for (int i = 0; i < 12; ++i)
            for (int j = 0; j < 64; ++j)
                pieces[i][j] = rng();
        for (int i = 0; i < 16; ++i)
            castling[i] = rng();
        for (int i = 0; i < 8; ++i)
            ep[i] = rng();
        turn = rng();
    }
};

static Zobrist zobrist;

// ---------------------------------------------------------------------------
// Piece Mapping
// ---------------------------------------------------------------------------
int piece_to_idx(std::string p) {
    if (p == "wP") return 0; if (p == "wN") return 1; if (p == "wB") return 2;
    if (p == "wR") return 3; if (p == "wQ") return 4; if (p == "wK") return 5;
    if (p == "bP") return 6; if (p == "bN") return 7; if (p == "bB") return 8;
    if (p == "bR") return 9; if (p == "bQ") return 10; if (p == "bK") return 11;
    return -1;
}

std::string idx_to_piece(int idx) {
    static const std::string names[] = {
        "wP", "wN", "wB", "wR", "wQ", "wK",
        "bP", "bN", "bB", "bR", "bQ", "bK"
    };
    return names[idx];
}

// ---------------------------------------------------------------------------
// GameState
// ---------------------------------------------------------------------------
struct Snap {
    int castling;
    std::optional<int> ep_sq;
    int captured_piece; // -1 if none
    int captured_sq;
    bool is_promotion;
    bool is_castling;
    uint64_t hash;
    int halfmove_clock;
};

class GameState {
public:
    Bitboard bitboards[12];
    Bitboard white_all, black_all, occupied;
    int castling_rights;
    std::optional<int> en_passant_sq;
    int current_turn;
    int halfmove_clock;
    uint64_t zobrist_hash;
    std::vector<Snap> history;
    std::vector<uint64_t> hash_history;

    GameState(py::dict py_bitboards, std::optional<int> castling = 15, std::optional<int> ep = std::nullopt) {
        for (int i = 0; i < 12; ++i) bitboards[i] = 0;
        
        for (auto item : py_bitboards) {
            std::string key = item.first.cast<std::string>();
            if (key.size() == 2) {
                int idx = piece_to_idx(key);
                if (idx != -1) bitboards[idx] = item.second.cast<uint64_t>();
            }
        }
        
        castling_rights = castling.value_or(15);
        en_passant_sq = ep;
        current_turn = WHITE;
        halfmove_clock = 0;
        update_occupancy();
        zobrist_hash = calculate_zobrist();
        hash_history.push_back(zobrist_hash);
    }

    void update_occupancy() {
        white_all = bitboards[0] | bitboards[1] | bitboards[2] | bitboards[3] | bitboards[4] | bitboards[5];
        black_all = bitboards[6] | bitboards[7] | bitboards[8] | bitboards[9] | bitboards[10] | bitboards[11];
        occupied = white_all | black_all;
    }

    uint64_t calculate_zobrist() {
        uint64_t h = 0;
        for (int i = 0; i < 12; ++i) {
            Bitboard tmp = bitboards[i];
            while (tmp) {
                int sq = __builtin_ctzll(tmp);
                h ^= zobrist.pieces[i][sq];
                tmp &= (tmp - 1);
            }
        }
        h ^= zobrist.castling[castling_rights];
        if (en_passant_sq) h ^= zobrist.ep[*en_passant_sq % 8];
        if (current_turn == BLACK) h ^= zobrist.turn;
        return h;
    }

    void make_move(std::pair<int, int> move, int p_idx) {
        int start = move.first;
        int end = move.second;
        uint64_t old_hash = zobrist_hash;

        Snap snap;
        snap.castling = castling_rights;
        snap.ep_sq = en_passant_sq;
        snap.captured_piece = -1;
        snap.captured_sq = -1;
        snap.is_promotion = false;
        snap.is_castling = false;
        snap.hash = old_hash;
        snap.halfmove_clock = halfmove_clock;

        Bitboard start_mask = 1ULL << start;
        Bitboard end_mask = 1ULL << end;
        int opp_start = (current_turn == WHITE) ? 6 : 0;
        int my_start = (current_turn == WHITE) ? 0 : 6;

        // Remove piece from start
        bitboards[p_idx] &= ~start_mask;
        zobrist_hash ^= zobrist.pieces[p_idx][start];

        // En-passant capture
        if ((p_idx == 0 || p_idx == 6) && en_passant_sq && end == *en_passant_sq) {
            int cap_sq = (current_turn == WHITE) ? end - 8 : end + 8;
            int opp_pawn = (current_turn == WHITE) ? 6 : 0;
            snap.captured_piece = opp_pawn;
            snap.captured_sq = cap_sq;
            bitboards[opp_pawn] &= ~(1ULL << cap_sq);
            zobrist_hash ^= zobrist.pieces[opp_pawn][cap_sq];
        } else {
            // Regular capture
            for (int i = opp_start; i < opp_start + 6; ++i) {
                if (bitboards[i] & end_mask) {
                    snap.captured_piece = i;
                    snap.captured_sq = end;
                    bitboards[i] &= ~end_mask;
                    zobrist_hash ^= zobrist.pieces[i][end];
                    // Rook capture revokes castling
                    if (i == 3 || i == 9) {
                        if (end == 0) castling_rights &= ~WQ;
                        else if (end == 7) castling_rights &= ~WK;
                        else if (end == 56) castling_rights &= ~BQ;
                        else if (end == 63) castling_rights &= ~BK;
                    }
                    break;
                }
            }
        }

        // Castling
        if ((p_idx == 5 || p_idx == 11) && std::abs(end - start) == 2) {
            snap.is_castling = true;
            int rook_idx = (current_turn == WHITE) ? 3 : 9;
            int rook_start, rook_end;
            if (end > start) { rook_start = end + 1; rook_end = end - 1; }
            else { rook_start = end - 2; rook_end = end + 1; }
            bitboards[rook_idx] &= ~(1ULL << rook_start);
            bitboards[rook_idx] |= (1ULL << rook_end);
            zobrist_hash ^= zobrist.pieces[rook_idx][rook_start];
            zobrist_hash ^= zobrist.pieces[rook_idx][rook_end];
        }

        // Promotion
        bool is_promo = false;
        if (p_idx == 0 || p_idx == 6) {
            int rank = end / 8;
            if ((current_turn == WHITE && rank == 7) || (current_turn == BLACK && rank == 0)) {
                is_promo = true;
                snap.is_promotion = true;
                int queen_idx = (current_turn == WHITE) ? 4 : 10;
                bitboards[queen_idx] |= end_mask;
                zobrist_hash ^= zobrist.pieces[queen_idx][end];
            }
        }

        if (!is_promo) {
            bitboards[p_idx] |= end_mask;
            zobrist_hash ^= zobrist.pieces[p_idx][end];
        }

        // Update hash for old state
        zobrist_hash ^= zobrist.castling[snap.castling];
        if (snap.ep_sq) zobrist_hash ^= zobrist.ep[*snap.ep_sq % 8];
        zobrist_hash ^= zobrist.turn;

        // Update castling rights
        if (p_idx == 5) castling_rights &= ~(WK | WQ);
        else if (p_idx == 11) castling_rights &= ~(BK | BQ);
        else if (p_idx == 3) {
            if (start == 0) castling_rights &= ~WQ;
            else if (start == 7) castling_rights &= ~WK;
        } else if (p_idx == 9) {
            if (start == 56) castling_rights &= ~BQ;
            else if (start == 63) castling_rights &= ~BK;
        }

        // Update ep square
        en_passant_sq = std::nullopt;
        if ((p_idx == 0 || p_idx == 6) && std::abs(end - start) == 16) {
            en_passant_sq = (start + end) / 2;
        }

        // Update hash for new state
        zobrist_hash ^= zobrist.castling[castling_rights];
        if (en_passant_sq) zobrist_hash ^= zobrist.ep[*en_passant_sq % 8];

        // Halfmove clock
        if (p_idx == 0 || p_idx == 6 || snap.captured_piece != -1) halfmove_clock = 0;
        else halfmove_clock++;

        update_occupancy();
        history.push_back(snap);
        hash_history.push_back(zobrist_hash);
        current_turn = (current_turn == WHITE) ? BLACK : WHITE;
    }

    void unmake_move(std::pair<int, int> move, int p_idx) {
        int start = move.first;
        int end = move.second;
        Snap snap = history.back();
        history.pop_back();
        hash_history.pop_back();

        zobrist_hash = snap.hash;
        halfmove_clock = snap.halfmove_clock;

        Bitboard start_mask = 1ULL << start;
        Bitboard end_mask = 1ULL << end;
        current_turn = (current_turn == WHITE) ? BLACK : WHITE;
        int my_start = (current_turn == WHITE) ? 0 : 6;

        if (snap.is_promotion) {
            int queen_idx = (current_turn == WHITE) ? 4 : 10;
            bitboards[queen_idx] &= ~end_mask;
        } else {
            bitboards[p_idx] &= ~end_mask;
        }

        bitboards[p_idx] |= start_mask;

        if (snap.is_castling) {
            int rook_idx = (current_turn == WHITE) ? 3 : 9;
            int rook_start, rook_end;
            if (end > start) { rook_start = end + 1; rook_end = end - 1; }
            else { rook_start = end - 2; rook_end = end + 1; }
            bitboards[rook_idx] &= ~(1ULL << rook_end);
            bitboards[rook_idx] |= (1ULL << rook_start);
        }

        if (snap.captured_piece != -1) {
            bitboards[snap.captured_piece] |= (1ULL << snap.captured_sq);
        }

        castling_rights = snap.castling;
        en_passant_sq = snap.ep_sq;
        update_occupancy();
    }

    void make_null_move() {
        if (en_passant_sq) zobrist_hash ^= zobrist.ep[*en_passant_sq % 8];
        zobrist_hash ^= zobrist.turn;
        en_passant_sq = std::nullopt;
        current_turn = (current_turn == WHITE) ? BLACK : WHITE;
    }

    void unmake_null_move(std::optional<int> prev_ep) {
        current_turn = (current_turn == WHITE) ? BLACK : WHITE;
        en_passant_sq = prev_ep;
        zobrist_hash ^= zobrist.turn;
        if (en_passant_sq) zobrist_hash ^= zobrist.ep[*en_passant_sq % 8];
    }

    bool is_draw_by_repetition() {
        int count = 0;
        for (uint64_t h : hash_history) if (h == zobrist_hash) count++;
        return count >= 3;
    }

    bool is_draw_by_fifty_moves() { return halfmove_clock >= 100; }
};

// ---------------------------------------------------------------------------
// Attack Detection
// ---------------------------------------------------------------------------
bool is_square_attacked(const GameState& gs, int sq, Color attacker) {
    int r = sq / 8, c = sq % 8;
    int start = (attacker == WHITE) ? 0 : 6;
    Bitboard occupied = gs.occupied;

    // Knights
    Bitboard knights = gs.bitboards[start + 1];
    static const int kn_dr[] = {-2,-2,-1,-1,1,1,2,2}, kn_dc[] = {-1,1,-2,2,-2,2,-1,1};
    for (int i = 0; i < 8; ++i) {
        int tr = r + kn_dr[i], tc = c + kn_dc[i];
        if (tr >= 0 && tr < 8 && tc >= 0 && tc < 8)
            if (knights & (1ULL << (tr * 8 + tc))) return true;
    }

    // King
    Bitboard king = gs.bitboards[start + 5];
    for (int dr = -1; dr <= 1; ++dr) {
        for (int dc = -1; dc <= 1; ++dc) {
            if (dr == 0 && dc == 0) continue;
            int tr = r + dr, tc = c + dc;
            if (tr >= 0 && tr < 8 && tc >= 0 && tc < 8)
                if (king & (1ULL << (tr * 8 + tc))) return true;
        }
    }

    // Pawns
    Bitboard pawns = gs.bitboards[start + 0];
    int pawn_dr = (attacker == WHITE) ? -1 : 1;
    for (int dc : {-1, 1}) {
        int tr = r + pawn_dr, tc = c + dc;
        if (tr >= 0 && tr < 8 && tc >= 0 && tc < 8)
            if (pawns & (1ULL << (tr * 8 + tc))) return true;
    }

    // Sliders
    Bitboard rq = gs.bitboards[start + 3] | gs.bitboards[start + 4];
    static const int r_dr[] = {0,0,1,-1}, r_dc[] = {1,-1,0,0};
    for (int i = 0; i < 4; ++i) {
        int tr = r + r_dr[i], tc = c + r_dc[i];
        while (tr >= 0 && tr < 8 && tc >= 0 && tc < 8) {
            int target = tr * 8 + tc;
            if (rq & (1ULL << target)) return true;
            if (occupied & (1ULL << target)) break;
            tr += r_dr[i]; tc += r_dc[i];
        }
    }

    Bitboard bq = gs.bitboards[start + 2] | gs.bitboards[start + 4];
    static const int b_dr[] = {1,1,-1,-1}, b_dc[] = {1,-1,1,-1};
    for (int i = 0; i < 4; ++i) {
        int tr = r + b_dr[i], tc = c + b_dc[i];
        while (tr >= 0 && tr < 8 && tc >= 0 && tc < 8) {
            int target = tr * 8 + tc;
            if (bq & (1ULL << target)) return true;
            if (occupied & (1ULL << target)) break;
            tr += b_dr[i]; tc += b_dc[i];
        }
    }
    return false;
}

// ---------------------------------------------------------------------------
// Move Generation
// ---------------------------------------------------------------------------
typedef std::pair<std::pair<int, int>, int> Move;

int get_king_sq(const GameState& gs, int my_start) {
    Bitboard bb = gs.bitboards[my_start + 5];
    return bb ? __builtin_ctzll(bb) : -1;
}

std::vector<Move> generate_pseudo_legal_moves(GameState& gs, Color color, bool check_legality = true) {
    std::vector<Move> moves;
    int my_start = (color == WHITE) ? 0 : 6;
    int opp_start = (color == WHITE) ? 6 : 0;
    Bitboard friendly = (color == WHITE) ? gs.white_all : gs.black_all;
    Bitboard enemy = (color == WHITE) ? gs.black_all : gs.white_all;
    Bitboard occupied = gs.occupied;
    Bitboard opp_king_bb = gs.bitboards[opp_start + 5];

    int pawn_dir = (color == WHITE) ? 8 : -8;
    int start_rank = (color == WHITE) ? 1 : 6;

    for (int p_idx = my_start; p_idx < my_start + 6; ++p_idx) {
        Bitboard tmp = gs.bitboards[p_idx];
        int p_type_idx = p_idx - my_start;

        while (tmp) {
            int sq = __builtin_ctzll(tmp);
            int r = sq / 8, c = sq % 8;
            tmp &= (tmp - 1);

            if (p_type_idx == 0) { // Pawn
                int fwd = sq + pawn_dir;
                if (fwd >= 0 && fwd < 64 && !(occupied & (1ULL << fwd))) {
                    moves.push_back({{sq, fwd}, p_idx});
                    if (r == start_rank) {
                        int fwd2 = sq + pawn_dir * 2;
                        if (!(occupied & (1ULL << fwd2))) moves.push_back({{sq, fwd2}, p_idx});
                    }
                }
                for (int dc : {-1, 1}) {
                    int tc = c + dc;
                    if (tc >= 0 && tc < 8) {
                        int target = (sq + pawn_dir) / 8 * 8 + tc;
                        if (target >= 0 && target < 64) {
                            bool is_ep = (gs.en_passant_sq && target == *gs.en_passant_sq);
                            if ((enemy & (1ULL << target) & ~opp_king_bb) || is_ep)
                                moves.push_back({{sq, target}, p_idx});
                        }
                    }
                }
            } else if (p_type_idx == 1) { // Knight
                static const int dr[] = {-2,-2,-1,-1,1,1,2,2}, dc[] = {-1,1,-2,2,-2,2,-1,1};
                for (int i = 0; i < 8; ++i) {
                    int tr = r + dr[i], tc = c + dc[i];
                    if (tr >= 0 && tr < 8 && tc >= 0 && tc < 8) {
                        int target = tr * 8 + tc;
                        if (!(friendly & (1ULL << target)) && !(opp_king_bb & (1ULL << target)))
                            moves.push_back({{sq, target}, p_idx});
                    }
                }
            } else if (p_type_idx == 5) { // King
                for (int dr = -1; dr <= 1; ++dr) {
                    for (int dc = -1; dc <= 1; ++dc) {
                        if (dr == 0 && dc == 0) continue;
                        int tr = r + dr, tc = c + dc;
                        if (tr >= 0 && tr < 8 && tc >= 0 && tc < 8) {
                            int target = tr * 8 + tc;
                            if (!(friendly & (1ULL << target)) && !(opp_king_bb & (1ULL << target)))
                                moves.push_back({{sq, target}, p_idx});
                        }
                    }
                }
                if (check_legality) {
                    Color opp_c = (color == WHITE) ? BLACK : WHITE;
                    if (color == WHITE && sq == 4) {
                        if ((gs.castling_rights & WK) && !(occupied & ((1ULL << 5) | (1ULL << 6))) &&
                            !is_square_attacked(gs, 4, opp_c) && !is_square_attacked(gs, 5, opp_c) && !is_square_attacked(gs, 6, opp_c))
                            moves.push_back({{4, 6}, 5});
                        if ((gs.castling_rights & WQ) && !(occupied & ((1ULL << 1) | (1ULL << 2) | (1ULL << 3))) &&
                            !is_square_attacked(gs, 4, opp_c) && !is_square_attacked(gs, 3, opp_c) && !is_square_attacked(gs, 2, opp_c))
                            moves.push_back({{4, 2}, 5});
                    } else if (color == BLACK && sq == 60) {
                        if ((gs.castling_rights & BK) && !(occupied & ((1ULL << 61) | (1ULL << 62))) &&
                            !is_square_attacked(gs, 60, opp_c) && !is_square_attacked(gs, 61, opp_c) && !is_square_attacked(gs, 62, opp_c))
                            moves.push_back({{60, 62}, 11});
                        if ((gs.castling_rights & BQ) && !(occupied & ((1ULL << 57) | (1ULL << 58) | (1ULL << 59))) &&
                            !is_square_attacked(gs, 60, opp_c) && !is_square_attacked(gs, 59, opp_c) && !is_square_attacked(gs, 58, opp_c))
                            moves.push_back({{60, 58}, 11});
                    }
                }
            } else { // Sliders
                static const int r_dr[] = {0,0,1,-1}, r_dc[] = {1,-1,0,0};
                static const int b_dr[] = {1,1,-1,-1}, b_dc[] = {1,-1,1,-1};
                std::vector<std::pair<int, int>> dirs;
                if (p_type_idx == 3 || p_type_idx == 4) for (int i = 0; i < 4; ++i) dirs.push_back({r_dr[i], r_dc[i]});
                if (p_type_idx == 2 || p_type_idx == 4) for (int i = 0; i < 4; ++i) dirs.push_back({b_dr[i], b_dc[i]});
                for (auto d : dirs) {
                    int tr = r + d.first, tc = c + d.second;
                    while (tr >= 0 && tr < 8 && tc >= 0 && tc < 8) {
                        int target = tr * 8 + tc;
                        Bitboard tmask = 1ULL << target;
                        if (friendly & tmask) break;
                        if (opp_king_bb & tmask) break;
                        moves.push_back({{sq, target}, p_idx});
                        if (occupied & tmask) break;
                        tr += d.first; tc += d.second;
                    }
                }
            }
        }
    }

    if (!check_legality) return moves;

    std::vector<Move> legal;
    Color opp_c = (color == WHITE) ? BLACK : WHITE;
    for (auto& m : moves) {
        gs.make_move(m.first, m.second);
        int ksq = get_king_sq(gs, color == WHITE ? 0 : 6);
        if (ksq >= 0 && !is_square_attacked(gs, ksq, opp_c)) legal.push_back(m);
        gs.unmake_move(m.first, m.second);
    }
    return legal;
}

// ---------------------------------------------------------------------------
// Evaluation
// ---------------------------------------------------------------------------
const int PIECE_VALUES[] = {100, 320, 330, 500, 900, 20000, 100, 320, 330, 500, 900, 20000};

static int PST_P[] = { 0,0,0,0,0,0,0,0, 50,50,50,50,50,50,50,50, 10,10,20,30,30,20,10,10, 5,5,10,25,25,10,5,5, 0,0,0,20,20,0,0,0, 5,-5,-10,0,0,-10,-5,5, 5,10,10,-20,-20,10,10,5, 0,0,0,0,0,0,0,0 };
static int PST_N[] = { -50,-40,-30,-30,-30,-30,-40,-50, -40,-20,0,0,0,0,-20,-40, -30,0,10,15,15,10,0,-30, -30,5,15,20,20,15,5,-30, -30,0,15,20,20,15,0,-30, -30,5,10,15,15,10,5,-30, -40,-20,0,5,5,0,-20,-40, -50,-40,-30,-30,-30,-30,-40,-50 };
static int PST_B[] = { -20,-10,-10,-10,-10,-10,-10,-20, -10,0,0,0,0,0,0,-10, -10,0,5,10,10,5,0,-10, -10,5,5,10,10,5,5,-10, -10,0,10,10,10,10,0,-10, -10,10,10,10,10,10,10,-10, -10,5,0,0,0,0,5,-10, -20,-10,-10,-10,-10,-10,-10,-20 };
static int PST_R[] = { 0,0,0,5,5,0,0,0, -5,0,0,0,0,0,0,-5, -5,0,0,0,0,0,0,-5, -5,0,0,0,0,0,0,-5, -5,0,0,0,0,0,0,-5, -5,0,0,0,0,0,0,-5, 5,10,10,10,10,10,10,5, 0,0,0,0,0,0,0,0 };
static int PST_Q[] = { -20,-10,-10,-5,-5,-10,-10,-20, -10,0,0,0,0,0,0,-10, -10,0,5,5,5,5,0,-10, -5,0,5,5,5,5,0,-5, 0,0,5,5,5,5,0,-5, -10,5,5,5,5,5,0,-10, -10,0,5,0,0,0,0,-10, -20,-10,-10,-5,-5,-10,-10,-20 };
static int PST_K_MG[] = { -30,-40,-40,-50,-50,-40,-40,-30, -30,-40,-40,-50,-50,-40,-40,-30, -30,-40,-40,-50,-50,-40,-40,-30, -30,-40,-40,-50,-50,-40,-40,-30, -20,-30,-30,-40,-40,-30,-30,-20, -10,-20,-20,-20,-20,-20,-20,-10, 20,20,0,0,0,0,20,20, 20,30,10,0,0,10,30,20 };
static int PST_K_EG[] = { -50,-40,-30,-20,-20,-30,-40,-50, -30,-20,-10,0,0,-10,-20,-30, -30,-10,20,30,30,20,-10,-30, -30,-10,30,40,40,30,-10,-30, -30,-10,30,40,40,30,-10,-30, -30,-10,20,30,30,20,-10,-30, -30,-30,0,0,0,0,-30,-30, -50,-30,-30,-30,-30,-30,-30,-50 };

int get_game_phase(const GameState& gs) {
    int total = (__builtin_popcountll(gs.bitboards[1]) + __builtin_popcountll(gs.bitboards[7])) * 1 +
                (__builtin_popcountll(gs.bitboards[2]) + __builtin_popcountll(gs.bitboards[8])) * 1 +
                (__builtin_popcountll(gs.bitboards[3]) + __builtin_popcountll(gs.bitboards[9])) * 2 +
                (__builtin_popcountll(gs.bitboards[4]) + __builtin_popcountll(gs.bitboards[10])) * 4;
    return std::min((total * 256) / 24, 256);
}

int evaluate_board(const GameState& gs) {
    int score = 0;
    int phase = get_game_phase(gs);

    for (int p_idx = 0; p_idx < 12; ++p_idx) {
        int color = (p_idx < 6) ? 1 : -1;
        int p_type = p_idx % 6;
        Bitboard tmp = gs.bitboards[p_idx];
        while (tmp) {
            int sq = __builtin_ctzll(tmp);
            tmp &= (tmp - 1);
            score += PIECE_VALUES[p_idx] * color;
            int pst_idx = (p_idx < 6) ? (sq ^ 56) : sq;
            if (p_type == 5) {
                int mg = PST_K_MG[pst_idx], eg = PST_K_EG[pst_idx];
                score += ((mg * phase + eg * (256 - phase)) / 256) * color;
            } else {
                int* pst = (p_type == 0) ? PST_P : (p_type == 1) ? PST_N : (p_type == 2) ? PST_B : (p_type == 3) ? PST_R : PST_Q;
                score += pst[pst_idx] * color;
            }
        }
        if (p_type == 2 && __builtin_popcountll(gs.bitboards[p_idx]) >= 2) score += 30 * color;
    }

    Bitboard pawns_w = gs.bitboards[0], pawns_b = gs.bitboards[6];
    for (int f = 0; f < 8; ++f) {
        Bitboard f_mask = 0x0101010101010101ULL << f;
        bool open_w = !(pawns_w & f_mask), open_b = !(pawns_b & f_mask);
        if (gs.bitboards[3] & f_mask) score += (open_w ? 10 : open_b ? 5 : 0);
        if (gs.bitboards[9] & f_mask) score -= (open_b ? 10 : open_w ? 5 : 0);
    }
    return score;
}

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------
const int INF = 10000000, MATE_SCORE = 100000;
struct TTEntry {
    int value, depth;
    std::string type;
    std::optional<std::pair<int, int>> move;
};
std::unordered_map<uint64_t, TTEntry> transposition_table;
std::pair<int, int> killer_moves[128][2];
std::map<std::tuple<int, int, int>, int> history_table;
long long nodes_searched = 0;

int capture_score(GameState& gs, int end_sq, int p_idx, int opp_start) {
    for (int i = opp_start; i < opp_start + 6; ++i) {
        if (gs.bitboards[i] & (1ULL << end_sq))
            return 10 * PIECE_VALUES[i] - PIECE_VALUES[p_idx] + 100000;
    }
    return 0;
}

void order_moves(std::vector<Move>& moves, GameState& gs, std::optional<std::pair<int, int>> tt_move = std::nullopt, int ply = 0) {
    int opp_start = (gs.current_turn == WHITE) ? 6 : 0;
    Bitboard enemy = (gs.current_turn == WHITE) ? gs.black_all : gs.white_all;
    std::vector<int> scores(moves.size());
    for (size_t i = 0; i < moves.size(); ++i) {
        auto& m = moves[i].first;
        int p_idx = moves[i].second;
        if (tt_move && m == *tt_move) scores[i] = 2000000;
        else {
            bool is_cap = enemy & (1ULL << m.second);
            bool is_ep = (p_idx % 6 == 0 && gs.en_passant_sq && m.second == *gs.en_passant_sq);
            if (is_cap || is_ep) scores[i] = is_cap ? capture_score(gs, m.second, p_idx, opp_start) : (10 * 100 - 100 + 100000);
            else if (p_idx % 6 == 0 && (m.second / 8 == 0 || m.second / 8 == 7)) scores[i] = 900000;
            else if (ply < 128 && m == killer_moves[ply][0]) scores[i] = 800000;
            else if (ply < 128 && m == killer_moves[ply][1]) scores[i] = 700000;
            else {
                auto key = std::make_tuple((int)gs.current_turn, p_idx, m.second);
                if (history_table.count(key)) scores[i] = history_table[key];
                else scores[i] = 0;
            }
        }
    }
    std::vector<size_t> indices(moves.size());
    std::iota(indices.begin(), indices.end(), 0);
    std::sort(indices.begin(), indices.end(), [&](size_t a, size_t b) { return scores[a] > scores[b]; });
    std::vector<Move> sorted(moves.size());
    for (size_t i = 0; i < moves.size(); ++i) sorted[i] = moves[indices[i]];
    moves = sorted;
}

int quiescence_search(GameState& gs, int alpha, int beta) {
    nodes_searched++;
    int multiplier = (gs.current_turn == WHITE) ? 1 : -1;
    int stand_pat = evaluate_board(gs) * multiplier;
    if (stand_pat >= beta) return beta;
    if (stand_pat > alpha) alpha = stand_pat;
    if (stand_pat + 900 < alpha) return alpha;

    std::vector<Move> moves = generate_pseudo_legal_moves(gs, (Color)gs.current_turn, true);
    Bitboard enemy = (gs.current_turn == WHITE) ? gs.black_all : gs.white_all;
    std::vector<Move> captures;
    for (auto& m : moves) if ((enemy & (1ULL << m.first.second)) || (gs.en_passant_sq && m.first.second == *gs.en_passant_sq) || (m.second % 6 == 0 && (m.first.second / 8 == 0 || m.first.second / 8 == 7))) captures.push_back(m);
    order_moves(captures, gs);

    for (auto& m : captures) {
        gs.make_move(m.first, m.second);
        int score = -quiescence_search(gs, -beta, -alpha);
        gs.unmake_move(m.first, m.second);
        if (score >= beta) return beta;
        if (score > alpha) alpha = score;
    }
    return alpha;
}

int negamax(GameState& gs, int depth, int alpha, int beta, int ply = 0, bool allow_null = true) {
    nodes_searched++;
    int orig_alpha = alpha;
    if (gs.is_draw_by_repetition() || gs.is_draw_by_fifty_moves()) return 0;

    uint64_t h = gs.zobrist_hash;
    std::optional<std::pair<int, int>> tt_move = std::nullopt;
    if (transposition_table.count(h)) {
        auto& entry = transposition_table[h];
        tt_move = entry.move;
        if (entry.depth >= depth) {
            if (entry.type == "exact") return entry.value;
            if (entry.type == "lower") alpha = std::max(alpha, entry.value);
            if (entry.type == "upper") beta = std::min(beta, entry.value);
            if (alpha >= beta) return entry.value;
        }
    }

    if (depth <= 0) return quiescence_search(gs, alpha, beta);

    int my_start = (gs.current_turn == WHITE) ? 0 : 6;
    Color mover_color = (Color)gs.current_turn;
    Color opp_c = (mover_color == WHITE) ? BLACK : WHITE;
    int ksq = get_king_sq(gs, my_start);
    bool in_check = ksq >= 0 && is_square_attacked(gs, ksq, opp_c);

    if (allow_null && !in_check && depth >= 3 && (gs.bitboards[my_start+1] | gs.bitboards[my_start+2] | gs.bitboards[my_start+3] | gs.bitboards[my_start+4])) {
        auto prev_ep = gs.en_passant_sq;
        gs.make_null_move();
        int score = -negamax(gs, depth - 1 - (depth >= 6 ? 3 : 2), -beta, -beta + 1, ply + 1, false);
        gs.unmake_null_move(prev_ep);
        if (score >= beta) return beta;
    }

    std::vector<Move> moves = generate_pseudo_legal_moves(gs, (Color)gs.current_turn, true);
    if (moves.empty()) return in_check ? (-MATE_SCORE + ply) : 0;
    order_moves(moves, gs, tt_move, ply);

    int best_val = -INF;
    std::optional<Move> best_move = std::nullopt;

    Bitboard enemy_before = (mover_color == WHITE) ? gs.black_all : gs.white_all;

    for (size_t i = 0; i < moves.size(); ++i) {
        auto& m = moves[i];
        bool is_capture = enemy_before & (1ULL << m.first.second);
        bool is_pawn_move = (m.second % 6 == 0);
        bool is_quiet = !is_capture && !is_pawn_move;

        gs.make_move(m.first, m.second);
        int nksq = get_king_sq(gs, opp_c == WHITE ? 0 : 6);
        bool gives_check = nksq >= 0 && is_square_attacked(gs, nksq, mover_color);
        int extension = (gives_check && depth < 15) ? 1 : 0;

        int score;
        if (depth >= 3 && i >= 4 && is_quiet && !in_check && !gives_check) {
            score = -negamax(gs, depth - 2, -alpha - 1, -alpha, ply + 1);
            if (score > alpha) score = -negamax(gs, depth - 1 + extension, -beta, -alpha, ply + 1);
        } else score = -negamax(gs, depth - 1 + extension, -beta, -alpha, ply + 1);

        gs.unmake_move(m.first, m.second);
        if (score > best_val) { best_val = score; best_move = m; }
        if (score > alpha) alpha = score;
        if (alpha >= beta) {
            if (is_quiet && ply < 128) {
                if (killer_moves[ply][0] != m.first) { killer_moves[ply][1] = killer_moves[ply][0]; killer_moves[ply][0] = m.first; }
            }
            history_table[std::make_tuple((int)mover_color, m.second, m.first.second)] += depth * depth;
            break;
        }
    }

    TTEntry& entry = transposition_table[h];
    entry.value = best_val; entry.depth = depth; entry.move = best_move ? std::optional(best_move->first) : std::nullopt;
    entry.type = (best_val <= orig_alpha) ? "upper" : (best_val >= beta) ? "lower" : "exact";

    return best_val;
}

// ---------------------------------------------------------------------------
// Entry Point
// ---------------------------------------------------------------------------
std::pair<py::tuple, int> get_best_move(GameState& gs, int max_depth, double optimal_time, double max_time) {
    auto start_time = std::chrono::steady_clock::now();
    nodes_searched = 0;
    std::vector<Move> legal = generate_pseudo_legal_moves(gs, (Color)gs.current_turn, true);
    if (legal.empty()) return {py::make_tuple(py::none(), ""), 0};

    Move overall_best_move = legal[0];
    int overall_best_val = -INF;

    for (int d = 1; d <= max_depth; ++d) {
        auto now = std::chrono::steady_clock::now();
        double elapsed = std::chrono::duration<double>(now - start_time).count();
        if (elapsed >= optimal_time && d > 1) break;

        order_moves(legal, gs, overall_best_move.first, 0);
        int alpha = -INF, beta = INF;
        int d_best_val = -INF;
        Move d_best_move = legal[0];

        bool timed_out = false;
        for (auto& m : legal) {
            auto inner_now = std::chrono::steady_clock::now();
            if (std::chrono::duration<double>(inner_now - start_time).count() >= max_time) {
                timed_out = true;
                break;
            }
            gs.make_move(m.first, m.second);
            int score = -negamax(gs, d - 1, -beta, -alpha, 1);
            gs.unmake_move(m.first, m.second);
            if (score > d_best_val) { d_best_val = score; d_best_move = m; }
            if (score > alpha) alpha = score;
        }
        
        if (timed_out) break;

        overall_best_move = d_best_move; 
        overall_best_val = d_best_val;
        
        now = std::chrono::steady_clock::now();
        elapsed = std::chrono::duration<double>(now - start_time).count();
        std::cout << "Depth " << d << " | " << elapsed << "s | score " << overall_best_val << " | nodes " << nodes_searched << std::endl;
        
        if (std::abs(overall_best_val) > MATE_SCORE / 2) break; // Stop if mate found
    }
    return {py::make_tuple(py::make_tuple(overall_best_move.first.first, overall_best_move.first.second), idx_to_piece(overall_best_move.second)), overall_best_val};
}

PYBIND11_MODULE(cpp_engine, m) {
    py::class_<GameState>(m, "GameState")
        .def(py::init<py::dict, std::optional<int>, std::optional<int>>())
        .def_readwrite("zobrist_hash", &GameState::zobrist_hash)
        .def_readwrite("current_turn", &GameState::current_turn);
    m.def("get_best_move", &get_best_move);
}
