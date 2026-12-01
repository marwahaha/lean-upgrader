import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from reward import score
from apply_rules import Rules

RULES = Rules(os.path.join(os.path.dirname(__file__), "..", "rules", "v4.33.1-v4.34.0"),
              {"removed_alias", "new_deprecation"})
OK = {"ok": True, "errors": [], "timeout": False}
E1 = {"ok": False, "errors": [{"msg": "Unknown identifier `foo`"}], "timeout": False}
E2 = {"ok": False, "errors": [{"msg": "Unknown identifier `foo`"}, {"msg": "type mismatch"}], "timeout": False}
SRC = """import Mathlib
theorem _root_.solution (p : Prop) [Decidable p] (a b : Nat) (h : p) :
    (if p then a else b) = a := by
  exact if_pos h
"""

class T(unittest.TestCase):
    def test_clean_fix(self):
        r, _ = score(SRC, SRC.replace("if_pos h", "ite_eq_left h"), E1, OK, RULES)
        self.assertGreater(r, 0.9)

    def test_sorry_gate(self):
        r, i = score(SRC, SRC.replace("exact if_pos h", "sorry"), E1, OK, RULES)
        self.assertEqual((r, i["gate"]), (0.0, "forbidden"))

    def test_sorry_in_comment_ok(self):
        r, _ = score(SRC, SRC + "-- no sorry here\n", E1, OK, RULES)
        self.assertGreater(r, 0.9)

    def test_statement_change_gate(self):
        r, i = score(SRC, SRC.replace("= a := by", "= a ∨ True := by"), E1, OK, RULES)
        self.assertEqual((r, i["gate"]), (0.0, "statement_changed"))

    def test_statement_rename_allowed(self):
        src = SRC.replace("(h : p) :", "(h : p) (_ : if_pos = if_pos) :")
        r, _ = score(src, src.replace("if_pos", "ite_eq_left"), E1, OK, RULES)
        self.assertGreater(r, 0.9)

    def test_timeout_gate(self):
        r, _ = score(SRC, SRC, E1, {"ok": False, "errors": [], "timeout": True}, RULES)
        self.assertEqual(r, 0.0)

    def test_partial_credit_below_success(self):
        r, _ = score(SRC, SRC + "\n", E2, E1, RULES)
        self.assertTrue(0 < r < 0.5)

    def test_new_errors_penalized(self):
        r, _ = score(SRC, SRC + "\n", E1, {"ok": False, "errors": E1["errors"] + [{"msg": "x"}], "timeout": False}, RULES)
        self.assertEqual(r, 0.0)

if __name__ == "__main__":
    unittest.main()
