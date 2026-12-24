import unittest
from studio.yamledit import card_add, card_replace, card_sequence, comment_help, edit_field, move_answered, safe_load

class YAML(unittest.TestCase):
    def test_block(self): self.assertEqual(edit_field("a: 1 # test\nb: 2\n",["a"],3),"a: 3 # test\nb: 2\n")
    def test_flow(self): self.assertEqual(edit_field("a: {b: 1, c: 2}",["a","b"],4),"a: {b: 4, c: 2}")
    def test_string(self): self.assertEqual(edit_field("a: x",["a"],"yes: no"),'a: "yes: no"')
    def test_number(self): self.assertEqual(edit_field("a: 1",["a"],1.5),"a: 1.5")
    def test_null(self): self.assertEqual(edit_field("a: 1",["a"],None),"a: null")
    def test_bool(self): self.assertEqual(edit_field("a: 1",["a"],True),"a: true")
    def test_json(self): self.assertEqual(edit_field('{"a":[0,1]}',["a",1],2),'{"a":[0,2]}')
    def test_non_scalar(self):
        with self.assertRaises(ValueError): edit_field("a: [1]",["a"],2)
    def test_bad_path(self):
        with self.assertRaises(ValueError): edit_field("a: 1",["b"],2)
    def test_comment(self): self.assertEqual(comment_help("a: 1 # hint")['["a"]'],"hint")
    def test_crlf(self): self.assertEqual(edit_field("a: 1\r\nb: 2\r\n",["a"],3),"a: 3\r\nb: 2\r\n")
    def test_alias(self):
        with self.assertRaises(ValueError): edit_field("a: &x 1\nb: *x",["a"],2)
    def test_tagged_scalar(self):
        with self.assertRaises(ValueError): edit_field("a: !!str x\n", ["a"], "y")
    def test_unreferenced_anchor(self):
        with self.assertRaises(ValueError): edit_field("a: &x 1\n", ["a"], 2)
    def test_nested_alias(self):
        with self.assertRaises(ValueError): edit_field("a: &x {b: 1}\nc: *x",["a","b"],2)
    def test_scientific(self): self.assertEqual(edit_field("a: 1",["a"],1e-7),"a: 1.0e-07")
    def test_multiline(self): self.assertEqual(edit_field("a: |\n  line\nb: 2\n",["a"],"new"),'a: "new"\nb: 2\n')

    def test_quoted_hash_help(self):
        self.assertEqual(comment_help('a: "x # y"\nb: {c: "# value"} # hint\n'),
                         {'["b"]': "hint"})

    def test_block_help(self):
        self.assertEqual(comment_help('a:  # hint\n  b: 1\n')['["a"]'], "hint")
        self.assertEqual(comment_help('a: # sequence hint\n  - item\n')['["a"]'], "sequence hint")

    def test_move_answered(self):
        text="# head\nopen_questions:\n  - Which camera?\n  - Which mount?  # note\nlast: 1 # keep\n"
        first=move_answered(text,0,"D405: wrist")
        data=safe_load(first)
        self.assertEqual(data["open_questions"],["Which mount?"])
        self.assertEqual(data["answered_questions"],[dict(question="Which camera?",answer="D405: wrist")])
        both=move_answered(first,0,"Same mount")
        data=safe_load(both)
        self.assertEqual(data["open_questions"],[])
        self.assertEqual([entry["answer"] for entry in data["answered_questions"]],["D405: wrist","Same mount"])
        self.assertIn("# head",both)
        self.assertIn("last: 1 # keep",both)

    def test_move_answered_with_an_empty_list(self):
        for empty in (" []",""," null"):
            with self.subTest(empty=empty):
                text="open_questions:\n  - Q1\n  - Q2\nanswered_questions:"+empty+"  # done\nlast: 1\n"
                out=move_answered(move_answered(text,0,"A1"),0,"A2")
                self.assertEqual(safe_load(out),dict(open_questions=[],answered_questions=[dict(question="Q1",answer="A1"),dict(question="Q2",answer="A2")],last=1))
                self.assertEqual(out.count("answered_questions:"),1)
        with self.assertRaisesRegex(ValueError,"must be a list"): move_answered("open_questions: [a]\nanswered_questions: x\n",0,"b")

    def test_move_answered_keeps_the_other_lines(self):
        text="open_questions:  # before S1\n  - Q1 # own\n  # asked by mail\n  - Q2\nlast: 1\n"
        first=move_answered(text,0,"A")
        self.assertIn("  # asked by mail\n  - Q2\n",first)
        self.assertNotIn("# own",first)
        self.assertIn("open_questions: []  # before S1\n",move_answered(first,0,"B"))
        block="open_questions:\n  - |\n    one\n    two\nlast: 1\n"
        self.assertEqual(safe_load(move_answered(block,0,"A")),dict(open_questions=[],last=1,answered_questions=[dict(question="one\ntwo\n",answer="A")]))
        self.assertEqual(safe_load(move_answered("open_questions: [a, b]\n",1,"c"))["open_questions"],["a"])

    def test_block_text_before_the_edit(self):
        text="objects:\n  - id: pouch\n    note: |\n      soft\n\n  - id: tray\nlast: 1\n"
        out=card_add(text,["objects",0],"mass",2)
        self.assertEqual(safe_load(out)["objects"],[dict(id="pouch",note="soft\n",mass=2),dict(id="tray")])
        text="items:\n  - |\n    keep\n  - drop\nlast: 1\n"
        self.assertEqual(safe_load(card_sequence(text,["items"],[],lambda value:value!="drop")),dict(items=["keep\n"],last=1))
        self.assertEqual(safe_load(card_add("a: [{id: 1}]\n",["a",0],"b",2)),dict(a=[dict(id=1,b=2)]))
        self.assertEqual(safe_load(card_replace("a: |\n  x\nb: 1\n",["a"],"y")),dict(a="y",b=1))

    def test_card_add_after_the_last_field(self):
        text="objects:\n  - id: pouch\n    size: {v: 1, src: script} # measured\n  - id: tray\nlast: 1\n"
        out=card_add(text,["objects",0],"mass",dict(v=2,src="human"))
        self.assertEqual(safe_load(out)["objects"][0],dict(id="pouch",size=dict(v=1,src="script"),mass=dict(v=2,src="human")))
        self.assertIn("# measured\n    mass:",out)
        self.assertEqual(safe_load(out)["objects"][1],dict(id="tray"))
        self.assertEqual(safe_load(card_add("a:\n  b: 1",["a"],"c",2)),dict(a=dict(b=1,c=2)))

    def test_card_sequence_keeps_other_entries(self):
        text="items:\n  - keep one # why\n  - drop\n  # about the next\nlast: 1\n"
        out=card_sequence(text,["items"],["new"],lambda value:value!="drop",last=True)
        self.assertEqual(safe_load(out),dict(items=["keep one","new"],last=1))
        self.assertIn("keep one # why",out)
