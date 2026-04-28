import unittest
import chess_engine.engine as engine
import chess_engine.engine.process as process

class TestProcess(unittest.TestCase):
    def test_get_bitboards(self):
        board = [
            ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
            ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
            ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"]
        ]
        bitboards = process.get_bitboards(board)
        self.assertEqual(bitboards['wP'], 0x000000000000FF00)
        self.assertEqual(bitboards['bP'], 0x00FF000000000000)

class TestEngine(unittest.TestCase):
    def setUp(self):
        self.empty_board = [["" for _ in range(8)] for _ in range(8)]

    def test_pawn_double_push(self):
        board = [x[:] for x in self.empty_board]
        board[6][4] = "wP" # E2
        board[1][4] = "bP" # E7
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        gs.current_turn = 'white'

        moves = engine.generate_pseudo_legal_moves(gs, 'white', check_legality=True)
        push_moves = [m[0] for m in moves if m[1] == 'wP']
        self.assertIn((12, 20), push_moves) # Single push E2-E3
        self.assertIn((12, 28), push_moves) # Double push E2-E4

        gs.make_move((12, 28), 'wP')
        self.assertEqual(gs.en_passant_sq, 20) # E3

    def test_en_passant(self):
        board = [x[:] for x in self.empty_board]
        board[3][4] = "wP" # E5 (36)
        board[3][3] = "bP" # D5 (35)
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        gs.current_turn = 'white'
        gs.en_passant_sq = 43 # D6

        moves = engine.generate_pseudo_legal_moves(gs, 'white', check_legality=True)
        push_moves = [m[0] for m in moves if m[1] == 'wP']
        self.assertIn((36, 43), push_moves)

        gs.make_move((36, 43), 'wP')
        self.assertEqual(gs.bitboards['bP'] & (1 << 35), 0)
        self.assertEqual(gs.bitboards['wP'] & (1 << 43), 1 << 43)

        gs.unmake_move((36, 43), 'wP')
        self.assertEqual(gs.bitboards['bP'] & (1 << 35), 1 << 35)
        self.assertEqual(gs.bitboards['wP'] & (1 << 36), 1 << 36)
        self.assertEqual(gs.en_passant_sq, 43)

    def test_pawn_promotion(self):
        board = [x[:] for x in self.empty_board]
        board[1][4] = "wP" # E7 (52)
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        gs.current_turn = 'white'

        moves = engine.generate_pseudo_legal_moves(gs, 'white', check_legality=True)
        push_moves = [m[0] for m in moves if m[1] == 'wP']
        self.assertIn((52, 60), push_moves) # E7-E8

        gs.make_move((52, 60), 'wP')
        self.assertEqual(gs.bitboards['wP'] & (1 << 60), 0)
        self.assertEqual(gs.bitboards['wQ'] & (1 << 60), 1 << 60)

        gs.unmake_move((52, 60), 'wP')
        self.assertEqual(gs.bitboards['wP'] & (1 << 52), 1 << 52)
        self.assertEqual(gs.bitboards['wQ'] & (1 << 60), 0)

    def test_knight_moves(self):
        board = [x[:] for x in self.empty_board]
        board[4][4] = "wN" # E4 (28)
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)

        moves = engine.generate_pseudo_legal_moves(gs, 'white', check_legality=False)
        knight_moves = [m[0] for m in moves if m[1] == 'wN']
        self.assertEqual(len(knight_moves), 8)

    def test_slider_moves(self):
        board = [x[:] for x in self.empty_board]
        board[4][4] = "wR" # E4 (28)
        board[4][5] = "wP" # F4 (blocker)
        board[4][2] = "bP" # C4 (capture)
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)

        moves = engine.generate_pseudo_legal_moves(gs, 'white', check_legality=False)
        rook_moves = [m[0] for m in moves if m[1] == 'wR']
        self.assertTrue(any(end == 26 for start, end in rook_moves)) # C4 is 26
        self.assertFalse(any(end == 29 for start, end in rook_moves)) # F4 is 29

    def test_is_square_attacked(self):
        board = [x[:] for x in self.empty_board]
        board[4][4] = "wR" # E4
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        gs.current_turn = 'black'

        self.assertTrue(engine.is_square_attacked(gs, 28 + 8, 'white'))
        self.assertFalse(engine.is_square_attacked(gs, 0, 'white'))

    def test_null_move(self):
        bb = process.get_bitboards(self.empty_board)
        gs = engine.GameState(bb)
        gs.current_turn = 'white'
        gs.en_passant_sq = 20

        gs.make_null_move()
        self.assertEqual(gs.current_turn, 'black')
        self.assertIsNone(gs.en_passant_sq)

        gs.unmake_null_move(20)
        self.assertEqual(gs.current_turn, 'white')
        self.assertEqual(gs.en_passant_sq, 20)

    def test_evaluate_board(self):
        board = [x[:] for x in self.empty_board]
        board[0][0] = "wQ"
        board[7][7] = "bK"
        board[0][7] = "wK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)

        score = engine.evaluate_board(gs)
        self.assertTrue(score > 500)

    def test_order_moves(self):
        board = [x[:] for x in self.empty_board]
        board[4][4] = "wR" # E4 (28)
        board[4][5] = "bP" # F4 (capture)
        board[7][7] = "wK"
        board[0][0] = "bK"

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)

        moves = engine.generate_pseudo_legal_moves(gs, 'white', check_legality=False)
        ordered = engine.order_moves(moves, gs)

        first_move = ordered[0]
        self.assertEqual(first_move[0][1], 29) # F4

    def test_zobrist_hash(self):
        board = [x[:] for x in self.empty_board]
        board[0][0] = "wK"
        board[7][7] = "bK"
        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        
        h1 = gs.zobrist_hash
        gs.make_move((0, 1), "wK")
        h2 = gs.zobrist_hash
        self.assertNotEqual(h1, h2)
        
        gs.unmake_move((0, 1), "wK")
        self.assertEqual(h1, gs.zobrist_hash)

    def test_draw_by_repetition(self):
        board = [x[:] for x in self.empty_board]
        board[0][0] = "wK"
        board[7][7] = "bK"
        bb = process.get_bitboards(board)
        # Use castling_rights=0 so moving kings doesn't change rights and thus the hash
        gs = engine.GameState(bb, castling_rights=0)

        # Occurrence 1: Initial position
        
        # Occurrence 2:
        gs.make_move((0, 1), "wK") 
        gs.make_move((63, 62), "bK") 
        gs.make_move((1, 0), "wK") 
        gs.make_move((62, 63), "bK") 
        self.assertFalse(gs.is_draw_by_repetition())
        
        # Occurrence 3:
        gs.make_move((0, 1), "wK") 
        gs.make_move((63, 62), "bK") 
        gs.make_move((1, 0), "wK") 
        gs.make_move((62, 63), "bK") 
        
        self.assertTrue(gs.is_draw_by_repetition())

    def test_draw_by_fifty_moves(self):
        bb = process.get_bitboards(self.empty_board)
        gs = engine.GameState(bb)
        gs.bitboards['wK'] = 1 << 0
        board = [x[:] for x in self.empty_board]
        board[0][0] = "wK"
        board[7][7] = "bK"
        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)

        for _ in range(50):
            gs.make_move((0, 1), 'wK')
            gs.make_move((63, 62), 'bK')
            gs.unmake_move((63, 62), 'bK') # This is not how we test fifty moves
            # Actually I need to make real moves
        
        gs.halfmove_clock = 100
        self.assertTrue(gs.is_draw_by_fifty_moves())

    def test_get_game_phase(self):
        # Midgame
        board = [
            ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
            ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
            ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"]
        ]
        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        self.assertEqual(engine.get_game_phase(gs), 256)

        # Endgame
        board_eg = [x[:] for x in self.empty_board]
        board_eg[0][0] = "wK"
        board_eg[7][7] = "bK"
        bb_eg = process.get_bitboards(board_eg)
        gs_eg = engine.GameState(bb_eg)
        self.assertEqual(engine.get_game_phase(gs_eg), 0)

    def test_search_functions(self):
        board = [x[:] for x in self.empty_board]
        board[0][0] = "bK"
        board[1][1] = "wQ"
        board[7][7] = "wK"
        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        
        # Test quiescence_search
        score_qs = engine.quiescence_search(gs, -engine.INF, engine.INF)
        self.assertIsInstance(score_qs, int)

        # Test negamax
        score_nm = engine.negamax(gs, 1, -engine.INF, engine.INF)
        self.assertIsInstance(score_nm, int)

    def test_get_best_move(self):
        board = [x[:] for x in self.empty_board]
        board[0][6] = "wR" # G8
        board[1][6] = "wR" # G7
        board[0][0] = "bK" # A8
        board[7][7] = "wK" # H1

        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        gs.current_turn = 'white'

        # Test new soft/hard TM signature
        best_move, score = engine.get_best_move(gs, 2, optimal_time=0.5, max_time=1.0)
        self.assertIsNotNone(best_move)

    def test_opening_book(self):
        # Initial board setup
        board = [
            ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
            ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
            ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"]
        ]
        bb = process.get_bitboards(board)
        gs = engine.GameState(bb)
        gs.current_turn = 'white'

        # This should hit the opening book and return instantly
        best_move, score = engine.get_best_move(gs, 5)

        self.assertIsNotNone(best_move)
        
        # Verify it's one of the standard first moves [e2e4, d2d4, g1f3, c2c4]
        import chess_engine.api.uci as uci
        uci_move = uci.translate_to_uci(best_move[0][0]) + uci.translate_to_uci(best_move[0][1])
        self.assertIn(uci_move, ["e2e4", "d2d4", "g1f3", "c2c4"])

    def test_time_allocation(self):
        # Test various scenarios for time allocation
        
        # 1. Opening with increment
        opt, mx = process.calculate_time_allocation(current_move=5, time_left=180, increment=2)
        self.assertAlmostEqual(opt, (180/40) + (2*0.8))
        self.assertEqual(mx, 90.0)

        # 2. Middlegame with increment
        opt, mx = process.calculate_time_allocation(current_move=20, time_left=100, increment=2)
        self.assertAlmostEqual(opt, (100/30) + (2*0.8))
        self.assertEqual(mx, 50.0)

        # 3. No-increment safety buffer
        opt, mx = process.calculate_time_allocation(current_move=20, time_left=10, increment=0)
        usable = 10 - 0.5
        self.assertAlmostEqual(opt, usable / 30)
        self.assertAlmostEqual(mx, usable / 15)

        # 4. Minimum time boundaries
        opt, mx = process.calculate_time_allocation(current_move=40, time_left=0.2, increment=0)
        self.assertEqual(opt, 0.1) # Minimum floor
        self.assertEqual(mx, 0.2) # Minimum floor

if __name__ == '__main__':
    unittest.main()
