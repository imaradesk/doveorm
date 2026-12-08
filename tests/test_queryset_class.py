"""
tests/test_queryset_class.py
A model can hand out its own QuerySet subclass via ``Meta.queryset_class``.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from doveorm import (
    AutoField,
    BooleanField,
    CharField,
    Database,
    Model,
    QuerySet,
    table,
)


class StampingQuerySet(QuerySet):
    """A project query class: an extra filter, and audited bulk updates."""

    def stamp(self):
        return self.where(stamped=True)

    def update(self, **values):
        values.setdefault("stamped", True)
        return super().update(**values)


class PagedQuerySet(QuerySet):
    """A query class that carries its own state, so it overrides ``_clone``."""

    def __init__(self, model_class):
        super().__init__(model_class)
        self._page_size = 10

    def page(self, size):
        clone = self._clone()
        clone._page_size = size
        return clone

    def _clone(self):
        clone = super()._clone()
        clone._page_size = self._page_size
        return clone


def make_db():
    return Database(":memory:")


class TestDefaultQuerySet(unittest.TestCase):
    def test_model_without_meta_uses_the_plain_queryset(self):
        class QcPlain(Model):
            name = CharField(max_length=20)

        QcPlain.use(make_db())
        QcPlain.create_table()

        self.assertIs(QcPlain._queryset_class, QuerySet)
        self.assertIs(type(QcPlain.where(name="x")), QuerySet)
        self.assertIs(type(QcPlain.all().order_by("name")), QuerySet)


class TestMetaQuerysetClass(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

        class QcStamped(Model):
            id = AutoField()
            name = CharField(max_length=20, nullable=False)
            stamped = BooleanField(default=False)

            class Meta:
                queryset_class = StampingQuerySet

        QcStamped.use(self.db)
        QcStamped.create_table()
        self.QcStamped = QcStamped

    def test_every_entry_point_returns_the_custom_class(self):
        M = self.QcStamped
        self.assertIs(M._queryset_class, StampingQuerySet)
        self.assertIs(type(M.where(name="x")), StampingQuerySet)
        self.assertIs(type(M.filter(name="x")), StampingQuerySet)
        self.assertIs(type(M.exclude(name="x")), StampingQuerySet)
        self.assertIs(type(M.all()), StampingQuerySet)

    def test_chaining_keeps_the_custom_class(self):
        qs = self.QcStamped.where(name="x").order_by("name").limit(1).offset(0)
        self.assertIs(type(qs), StampingQuerySet)

    def test_custom_method_is_available(self):
        self.QcStamped.create(name="a")
        self.QcStamped.create(name="b", stamped=True)
        names = [row.name for row in self.QcStamped.all().stamp()]
        self.assertEqual(names, ["b"])

    def test_custom_update_override_runs(self):
        self.QcStamped.create(name="a")
        changed = self.QcStamped.where(name="a").update(name="renamed")
        self.assertEqual(changed, 1)
        row = self.QcStamped.all().first()
        self.assertEqual(row.name, "renamed")
        self.assertTrue(row.stamped)

    def test_clone_keeps_filters(self):
        self.QcStamped.create(name="a")
        self.QcStamped.create(name="b")
        rows = self.QcStamped.where(name="a").order_by("name").get()
        self.assertEqual([row.name for row in rows], ["a"])

    def test_find_still_works(self):
        row = self.QcStamped.create(name="a")
        self.assertEqual(self.QcStamped.find(row.id).name, "a")


class TestInheritance(unittest.TestCase):
    def test_abstract_base_passes_its_queryset_down(self):
        class QcBase(Model):
            id = AutoField()

            class Meta:
                abstract = True
                queryset_class = StampingQuerySet

        class QcChildA(QcBase):
            name = CharField(max_length=20)
            stamped = BooleanField(default=False)

        class QcChildB(QcBase):
            name = CharField(max_length=20)
            stamped = BooleanField(default=False)

            class Meta:
                table_name = "qc_child_b"

        for child in (QcChildA, QcChildB):
            self.assertIs(child._queryset_class, StampingQuerySet)
            self.assertIs(type(child.all()), StampingQuerySet)

    def test_subclass_can_override_the_base(self):
        class QcBase2(Model):
            id = AutoField()

            class Meta:
                abstract = True
                queryset_class = StampingQuerySet

        class QcOther(QcBase2):
            name = CharField(max_length=20)

            class Meta:
                queryset_class = PagedQuerySet

        self.assertIs(QcOther._queryset_class, PagedQuerySet)


class TestTableDecorator(unittest.TestCase):
    def test_table_decorator_sets_the_queryset_class(self):
        @table(name="qc_decorated", queryset_class=StampingQuerySet)
        class QcDecorated(Model):
            name = CharField(max_length=20)
            stamped = BooleanField(default=False)

        QcDecorated.use(make_db())
        QcDecorated.create_table()

        self.assertIs(QcDecorated._queryset_class, StampingQuerySet)
        self.assertIs(type(QcDecorated.all()), StampingQuerySet)


class TestCloneContract(unittest.TestCase):
    def test_subclass_state_survives_chaining(self):
        class QcPaged(Model):
            name = CharField(max_length=20)

            class Meta:
                queryset_class = PagedQuerySet

        qs = QcPaged.where(name="x").page(5).order_by("name")
        self.assertIs(type(qs), PagedQuerySet)
        self.assertEqual(qs._page_size, 5)


class TestValidation(unittest.TestCase):
    def test_queryset_class_must_be_a_queryset_subclass(self):
        with self.assertRaises(TypeError):
            class QcBad(Model):
                name = CharField(max_length=10)

                class Meta:
                    queryset_class = dict

    def test_queryset_class_must_be_a_class(self):
        with self.assertRaises(TypeError):
            class QcBadValue(Model):
                name = CharField(max_length=10)

                class Meta:
                    queryset_class = "not-a-class"


if __name__ == "__main__":
    unittest.main()
