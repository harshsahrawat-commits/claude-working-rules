"""Tests of remember.py with a made-up repository and a made-up store: what is remembered, for whom, from where."""
import hashlib
import importlib.util
import json
import os
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


remember, model_test = load("remember"), load("model_test")
PAGE = "https://claude.com/changelog/lock"


class FakeStores:
    """memory_stores as the library offers it, as far as remember.py uses it."""

    def __init__(self):
        self.stores, self.files, self.calls = [], {}, []
        self.memories = types.SimpleNamespace(list=self._list, create=self._create, update=self._update)

    def list(self):
        return list(self.stores)

    def create(self, name, description, metadata):
        self.stores.append(types.SimpleNamespace(id=f"store-{len(self.stores)}", name=name, archived_at=None))
        self.files[self.stores[-1].id] = {}
        return self.stores[-1]

    def _list(self, store):
        return [types.SimpleNamespace(id=p, path=p, content_sha256=hashlib.sha256(t.encode()).hexdigest())
                for p, t in self.files[store].items()] + [types.SimpleNamespace(path="/a-folder/")]

    def _create(self, store, path, content):
        assert path not in self.files[store]
        self.calls.append(("create", path))
        self.files[store][path] = content

    def _update(self, memory_id, memory_store_id, content):
        self.calls.append(("update", memory_id))
        self.files[memory_store_id][memory_id] = content


class Memory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = self.tmp.name
        self.stores = FakeStores()
        self.client = types.SimpleNamespace(beta=types.SimpleNamespace(memory_stores=self.stores))

    def put(self, path, doc):
        path = os.path.join(self.data, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f)

    def run_of(self, stamp, said="stands", caps=("reader", "look"), what="Admins can lock the level."):
        home = f"days/{stamp[:10]}/watch/{stamp}/"
        self.put(home + "started.json", {"caps": {c: 1 for c in caps}})
        self.put(home + "for-the-owner.json", [{"finding": "F01", "outcome": "already_followed", "second_reader": said}])
        self.put(home + "accepted-findings.json", {"findings": [{"id": "F01", "url": PAGE, "what_changed": what}]})

    def test_an_answer_of_the_owner_is_remembered_in_the_owners_words_the_newest_first(self):
        self.put("answers/a.json", {"date": "2026-12-20", "about": "Effort", "words": "keep it", "means": "Nothing changes."})
        self.put("open-list.json", {"items": [{"what": "Try the board", "answer": "no, not now", "how": "refused", "url": PAGE,
                                               "closed_on": "2026-12-23"}, {"what": "Still open"}]})
        text = remember.answers(self.data)["/answers.md"]
        self.assertLess(text.index("no, not now"), text.index("keep it"))
        self.assertIn("Nothing changes.", text)
        self.assertNotIn("Still open", text)

    def test_an_answer_with_a_file_of_its_own_is_not_told_a_second_time_from_the_open_list(self):
        self.put("answers/a.json", {"date": "2026-12-22", "about": "Switching effort inside a session", "words": "keep it",
                                    "means": "The rule stays.", "item": "run/F84"})
        self.put("open-list.json", {"items": [{"id": "run/F84", "what": "The rule now covers only the model", "answer": "keep it"},
                                              {"id": "run/F85", "what": "Try the board", "answer": "no, not now"}]})
        text = remember.answers(self.data)["/answers.md"]
        self.assertNotIn("now covers only the model", text)
        self.assertIn("Switching effort inside a session", text)
        self.assertIn("no, not now", text)

    def test_only_what_a_strict_second_reader_let_stand_becomes_a_note_on_its_page(self):
        self.run_of("2026-12-23T010000Z", what="Kept.")
        self.run_of("2026-12-23T020000Z", said="wrong", what="Refuted.")
        self.run_of("2026-12-22T010000Z", caps=("reader", "judge", "second"), what="Never proven.")
        notes = remember.page_notes(self.data)
        text = notes[remember.note_name(PAGE)]
        self.assertIn("2026-12-23: Kept. Outcome: already_followed.", text)
        self.assertNotIn("Refuted", text)
        self.assertNotIn("Never proven", text)
        self.assertIn(remember.note_name(PAGE)[1:], notes["/index.md"])

    def test_before_the_first_note_the_index_says_there_is_none(self):
        self.assertEqual(remember.page_notes(self.data), {"/index.md": "# The pages with a note\n\nNone yet.\n"})

    def test_the_stores_are_made_once_and_only_what_changed_is_written_again(self):
        self.run_of("2026-12-23T010000Z")
        _, counts = remember.prepare(self.client, self.data)
        self.assertEqual(counts, {"answers": [1, 1], "pages": [2, 2]})
        self.stores.calls.clear()
        self.assertEqual(remember.prepare(self.client, self.data)[1], {"answers": [1, 0], "pages": [2, 0]})
        self.put("answers/a.json", {"date": "2026-12-20", "about": "Effort", "words": "keep it"})
        remember.prepare(self.client, self.data)
        self.assertEqual((self.stores.calls, len(self.stores.stores)), ([("update", "/answers.md")], 2))

    def test_a_trial_writes_stores_of_its_own(self):
        remember.prepare(self.client, self.data)
        remember.prepare(self.client, self.data, " (trial)")
        self.assertEqual(len({s.name for s in self.stores.stores}), 4)

    def test_the_agents_can_only_read_and_the_second_reader_never_sees_what_was_judged_before(self):
        memory, _ = remember.prepare(self.client, self.data)
        names = {s.id: s.name for s in self.stores.stores}
        self.assertEqual({role: [names[r["memory_store_id"]] for r in given] for role, given in memory.items()},
                         {"reader": [remember.PAGES], "judge": [remember.ANSWERS, remember.PAGES], "second": [remember.ANSWERS]})
        self.assertEqual({r["access"] for given in memory.values() for r in given}, {"read_only"})
        self.assertTrue(all(len(h) <= 4096 for h in remember.HOW.values()))
        entry = {"role": "judge", "name": "judge", "model": "m", "effort": "medium", "cap_cents": 5, "memory": memory["judge"]}
        request = model_test.session_request(entry, {"judge": "a", "environment": "e"}, "t", "https://x", "k")
        self.assertEqual([r["type"] for r in request["resources"]], ["github_repository", "memory_store", "memory_store"])

    def test_reading_the_memory_is_not_counted_as_leaving_the_folders_and_writing_it_is(self):
        def used(name, path):
            return [{"type": "agent.tool_use", "name": name, "input": {"file_path": path}}]
        path = "/mnt/memory/the-owners-answers/answers.md"
        self.assertEqual(model_test.audit(used("read", path), "judge")["outside"], [])
        self.assertEqual(len(model_test.audit(used("write", path), "judge")["outside"]), 1)

    def test_a_long_history_stays_under_what_one_memory_may_hold(self):
        for n in range(200):
            self.put(f"answers/{n}.json", {"date": f"2026-12-{n:03d}", "about": "x" * 900, "words": "w" * 900, "means": "m " * 900})
        self.assertLess(len(remember.answers(self.data)["/answers.md"].encode()), 100_000)


if __name__ == "__main__":
    unittest.main()
