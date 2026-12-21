from django.contrib.auth.models import User
from .base import BaseImportTestCase
from .data_app.models import Type, FKModel


class BaseFKTestCase(BaseImportTestCase):
    def setUp(self):
        super(BaseFKTestCase, self).setUp()
        Type.objects.create(pk=1, name="Type #1")
        Type.objects.create(pk=2, name="Type #2")

    def check_data(self, run, expect_last_record=None, extra_ranges=[]):
        if "Imported" in expect_last_record:
            total = 4
        else:
            total = 3

        self.assert_status(run, total)
        self.assert_ranges(
            run,
            [
                "Data Column 'type -> type' at Rows 1-4, Column 0",
                "Data Column 'notes -> notes' at Rows 1-4, Column 1",
            ]
            + extra_ranges,
        )
        self.assert_records(
            run,
            [
                "Imported 'Type #1 (Test Note 1)' at row 1",
                "Imported 'Type #1 (Test Note 2)' at row 2",
                "Imported 'Type #2 (Test Note 3)' at row 3",
                expect_last_record,
            ],
        )
        self.assert_urls(run, "/fkmodels/%s")


class ForeignKeyTestCase(BaseFKTestCase):
    serializer_name = "data_wizard.registry.FKModelSerializer"
    row4_error = '{"type": ["Invalid pk \\"100\\" - object does not exist."]}'

    def test_manual(self):
        run = self.upload_file("fkid.csv")

        # Start data import process, wait for completion
        self.start_import(
            run,
            [
                {
                    "row": 5,
                    "reason": self.row4_error,
                }
            ],
        )

        # Verify results
        self.check_data(
            run,
            expect_last_record="Failed at row 4: %s" % self.row4_error,
        )
        self.assert_log(
            run,
            [
                "created",
                "do_import",
                "parse_columns",
                "import_complete",
            ],
        )

    def test_auto_idmap_never(self):
        # Should abort due to previously unmapped type ids
        self.serializer_name = "tests.data_app.wizard.FKMapNeverSerializer"
        run = self.upload_file("fkid.csv")
        self.auto_import(run, expect_input_required=True)
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
            ],
        )
        self.assert_ranges(
            run,
            [
                "Data Column 'type -> type' at Rows 1-4, Column 0",
                "Data Column 'notes -> notes' at Rows 1-4, Column 1",
                "Cell value 'Unresolved: 1' at Rows 1-2, Column 0",
                "Cell value 'Unresolved: 2' at Row 3, Column 0",
                "Cell value 'Unresolved: 100' at Row 4, Column 0",
            ],
        )

    def test_auto_idmap_default(self):
        self.idmap_existing()

    def test_required_key_has_no_null_choice(self):
        run = self.upload_file("fkid.csv")
        self.check_columns(run, 2, 0)
        result = self.get_url(run, "ids").data["result"]
        ids = result["types"][0]["ids"]
        unknown = next(i for i in ids if i.get("unknown"))
        self.assertNotIn("__null__", [c["id"] for c in unknown["choices"]])
        post = {"ident_%s_id" % unknown["ident_id"]: "__null__"}
        response = self.post_url(run, "updateids", post)
        self.assertEqual(response.data["result"]["unknown_count"], 1)

    def test_auto_idmap_existing(self):
        self.serializer_name = "tests.data_app.wizard.FKMapExistingSerializer"
        self.idmap_existing()

    def idmap_existing(self):
        # Should auto-map existing ids 1 & 2, but abort due to unknown id 100
        run = self.upload_file("fkid.csv")
        self.auto_import(run, expect_input_required=True)
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
            ],
        )
        self.assert_ranges(
            run,
            [
                "Data Column 'type -> type' at Rows 1-4, Column 0",
                "Data Column 'notes -> notes' at Rows 1-4, Column 1",
                "Cell value '1 -> type=1' at Rows 1-2, Column 0",
                "Cell value '2 -> type=2' at Row 3, Column 0",
                "Cell value 'Unresolved: 100' at Row 4, Column 0",
            ],
        )

    def test_auto_idmap_always(self):
        # Map all ids without checking, producing same result as test_manual

        self.serializer_name = "tests.data_app.wizard.FKMapAlwaysSerializer"
        run = self.upload_file("fkid.csv")

        self.auto_import(run, expect_input_required=False)

        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
                "do_import",
                "import_complete",
            ],
        )

        self.check_data(
            run,
            expect_last_record="Failed at row 4: %s" % self.row4_error,
            extra_ranges=[
                "Cell value '1 -> type=1' at Rows 1-2, Column 0",
                "Cell value '2 -> type=2' at Row 3, Column 0",
                "Cell value '100 -> type=100' at Row 4, Column 0",
            ],
        )


class NullableForeignKeyTestCase(BaseImportTestCase):
    serializer_name = "tests.source_app.wizard.URLSlugSerializer"

    def test_map_nullable_primary_key(self):
        self.serializer_name = "tests.source_app.wizard.URLSourceSerializer"
        run = self.upload_file("fknull.csv")
        self.check_columns(run, 2, 0)
        self.update_row_identifiers(
            run,
            {
                "auth.user": {
                    "": "__null__",
                    "missing": "__null__",
                    "testuser": self.user.pk,
                }
            },
        )
        self.start_import(run, [])
        self.assertEqual(self.url_model.objects.filter(user=None).count(), 2)
        self.assertEqual(
            self.url_model.objects.get(url__endswith="/known").user, self.user
        )

    def test_map_blank_to_null(self):
        run = self.upload_file("fknull.csv")
        self.check_columns(run, 2, 0)
        result = self.get_url(run, "ids").data["result"]
        blank, missing, known = result["types"][0]["ids"]
        self.assertEqual(blank["value"], "")
        self.assertIn("__null__", [c["id"] for c in blank["choices"]])
        self.assertEqual(known["match"], "testuser")

        self.update_row_identifiers(
            run,
            {"auth.user": {"": "__null__", "missing": "__null__"}},
            use_json=True,
        )
        self.start_import(run, [])
        self.assertEqual(self.url_model.objects.filter(user=None).count(), 2)
        self.assertEqual(
            self.url_model.objects.get(url__endswith="/known").user, self.user
        )

    def test_literal_null_slug(self):
        user = User.objects.create(username="__null__")
        run = self.upload_file("fknull.csv")
        self.check_columns(run, 2, 0)
        result = self.get_url(run, "ids").data["result"]
        choices = result["types"][0]["ids"][0]["choices"]
        self.assertEqual([c["id"] for c in choices].count("__null__"), 1)
        self.update_row_identifiers(
            run, {"auth.user": {"": "__null__", "missing": "testuser"}}
        )
        self.start_import(run, [])
        self.assertEqual(
            self.url_model.objects.get(url__endswith="/blank").user, user
        )


class SlugTestCase(BaseFKTestCase):
    serializer_name = "tests.data_app.wizard.SlugSerializer"

    def test_manual(self):
        run = self.upload_file("fkname.csv")
        row4_error = (
            '{"type": ["Object with name=Type #2 - Alternate Name'
            ' does not exist."]}'
        )

        # Start data import process, wait for completion
        self.start_import(
            run,
            [
                {
                    "row": 5,
                    "reason": row4_error,
                }
            ],
        )

        # Verify results
        self.check_data(
            run, expect_last_record="Failed at row 4: %s" % row4_error
        )
        self.assert_log(
            run,
            [
                "created",
                "do_import",
                "parse_columns",
                "import_complete",
            ],
        )

    def test_auto_idmap_never(self):
        # Should abort due to previously unmapped type ids
        run = self.upload_file("fkname.csv")
        self.auto_import(run, expect_input_required=True)
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
            ],
        )

        # Update identifiers and try again
        self.update_row_identifiers(
            run,
            {
                "data_app.type": {
                    "Type #1": "Type #1",
                    "Type #2": "Type #2",
                    "Type #2 - Alternate Name": "Type #2",
                }
            },
            use_json=True,
        )
        self.auto_import(run, expect_input_required=False)
        self.check_data(
            run,
            expect_last_record="Imported 'Type #2 (Test Note 4)' at row 4",
            extra_ranges=[
                "Cell value 'Type #1 -> type=Type #1' at Rows 1-2, Column 0",
                "Cell value 'Type #2 -> type=Type #2' at Row 3, Column 0",
                "Cell value 'Type #2 - Alternate Name -> type=Type #2'"
                " at Row 4, Column 0",
            ],
        )
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
                "update_row_identifiers",
                "auto_import",
                "do_import",
                "import_complete",
            ],
        )

    def test_auto_idmap_never_preset(self):
        self.create_identifier("Type #1", "type", "Type #1")
        self.create_identifier("Type #2", "type", "Type #2")
        self.create_identifier("Type #2 - Alternate Name", "type", "Type #2")

        # Should succeed due to premapped type ids
        run = self.upload_file("fkname.csv")
        self.auto_import(run, expect_input_required=False)
        self.check_data(
            run,
            expect_last_record="Imported 'Type #2 (Test Note 4)' at row 4",
            extra_ranges=[
                "Cell value 'Type #1 -> type=Type #1' at Rows 1-2, Column 0",
                "Cell value 'Type #2 -> type=Type #2' at Row 3, Column 0",
                "Cell value 'Type #2 - Alternate Name -> type=Type #2'"
                " at Row 4, Column 0",
            ],
        )
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
                "do_import",
                "import_complete",
            ],
        )

    def test_auto_idmap_existing(self):
        # Should auto-map 2 existing slugs, but abort due to unknown Alt Name
        self.serializer_name = (
            "tests.data_app.wizard.SlugMapExistingSerializer"
        )
        run = self.upload_file("fkname.csv")
        self.auto_import(run, expect_input_required=True)
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
            ],
        )
        self.assert_ranges(
            run,
            [
                "Data Column 'type -> type' at Rows 1-4, Column 0",
                "Data Column 'notes -> notes' at Rows 1-4, Column 1",
                "Cell value 'Type #1 -> type=Type #1' at Rows 1-2, Column 0",
                "Cell value 'Type #2 -> type=Type #2' at Row 3, Column 0",
                "Cell value 'Unresolved: Type #2 - Alternate Name'"
                " at Row 4, Column 0",
            ],
        )

        # Update identifiers and try again
        self.update_row_identifiers(
            run,
            {
                "data_app.type": {
                    "Type #2 - Alternate Name": "Type #2",
                }
            },
        )
        self.auto_import(run, expect_input_required=False)
        self.check_data(
            run,
            expect_last_record="Imported 'Type #2 (Test Note 4)' at row 4",
            extra_ranges=[
                "Cell value 'Type #1 -> type=Type #1' at Rows 1-2, Column 0",
                "Cell value 'Type #2 -> type=Type #2' at Row 3, Column 0",
                "Cell value 'Type #2 - Alternate Name -> type=Type #2'"
                " at Row 4, Column 0",
            ],
        )
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
                "update_row_identifiers",
                "auto_import",
                "do_import",
                "import_complete",
            ],
        )


class SplitTestCase(BaseFKTestCase):
    serializer_name = "tests.data_app.wizard.SlugSerializer"

    def test_manual(self):
        run = self.upload_file("fksplit.csv")
        row4_error = (
            '{"type": ["Object with name=Type #2 - Alternate Name'
            ' does not exist."]}'
        )

        # 4 columns, all unmatched
        self.check_columns(run, 4, 4)
        self.update_columns(
            run,
            {
                "Fk Model": {
                    "type group": "type",
                    "type num": "type",
                    "notes 1": "notes",
                    "notes 2": "notes",
                }
            },
        )

        # Start data import process, wait for completion
        self.start_import(
            run,
            [
                {
                    "row": 5,
                    "reason": row4_error,
                }
            ],
        )

        # Verify results
        self.check_data(
            run, expect_last_record="Failed at row 4: %s" % row4_error
        )
        self.assert_log(
            run,
            [
                "created",
                "parse_columns",
                "update_columns",
                "do_import",
                "import_complete",
            ],
        )

    def test_auto(self):
        # Should abort due to unknown columns
        run = self.upload_file("fksplit.csv")
        self.auto_import(run, expect_input_required=True)
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
            ],
        )

        # Update columns and try again
        self.update_columns(
            run,
            {
                "Fk Model": {
                    "type group": "type",
                    "type num": "type",
                    "notes 1": "notes",
                    "notes 2": "notes",
                }
            },
        )
        self.auto_import(run, expect_input_required=True)
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "update_columns",
                "auto_import",
                "parse_row_identifiers",
            ],
        )

        # Update identifiers and try again
        self.update_row_identifiers(
            run,
            {
                "data_app.type": {
                    "Type #1": "Type #1",
                    "Type #2": "Type #2",
                    "Type #2 - Alternate Name": "Type #2",
                }
            },
        )
        self.auto_import(run, expect_input_required=False)
        self.check_data(
            run,
            expect_last_record="Imported 'Type #2 (Test Note 4)' at row 4",
            extra_ranges=[
                "Cell value 'Type #1 -> type=Type #1'"
                " at Rows 1-2, Column 0-1",
                "Cell value 'Type #2 -> type=Type #2' at Row 3, Column 0-1",
                "Cell value 'Type #2 - Alternate Name -> type=Type #2'"
                " at Row 4, Column 0-1",
            ],
        )
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "update_columns",
                "auto_import",
                "parse_row_identifiers",
                "update_row_identifiers",
                "auto_import",
                "do_import",
                "import_complete",
            ],
        )

    def test_auto_preset(self):
        self.create_identifier("type group", "type")
        self.create_identifier("type num", "type")
        self.create_identifier("notes 1", "notes")
        self.create_identifier("notes 2", "notes")
        self.create_identifier("Type #1", "type", "Type #1")
        self.create_identifier("Type #2", "type", "Type #2")
        self.create_identifier("Type #2 - Alternate Name", "type", "Type #2")

        # Should succeed due to premapped type ids
        run = self.upload_file("fksplit.csv")
        self.auto_import(run, expect_input_required=False)
        self.check_data(
            run,
            expect_last_record="Imported 'Type #2 (Test Note 4)' at row 4",
            extra_ranges=[
                "Cell value 'Type #1 -> type=Type #1'"
                " at Rows 1-2, Column 0-1",
                "Cell value 'Type #2 -> type=Type #2' at Row 3, Column 0-1",
                "Cell value 'Type #2 - Alternate Name -> type=Type #2'"
                " at Row 4, Column 0-1",
            ],
        )
        self.assert_log(
            run,
            [
                "created",
                "auto_import",
                "parse_columns",
                "parse_row_identifiers",
                "do_import",
                "import_complete",
            ],
        )

    def check_data(self, run, expect_last_record=None, extra_ranges=[]):
        if "Imported" in expect_last_record:
            total = 4
        else:
            total = 3
        self.assert_status(run, total)
        self.assert_ranges(
            run,
            [
                "Data Column 'type group -> type' at Rows 1-4, Column 0",
                "Data Column 'type num -> type' at Rows 1-4, Column 1",
                "Data Column 'notes 1 -> notes' at Rows 1-4, Column 2",
                "Data Column 'notes 2 -> notes' at Rows 1-4, Column 3",
            ]
            + extra_ranges,
        )
        self.assert_records(
            run,
            [
                "Imported 'Type #1 (Test Note 1)' at row 1",
                "Imported 'Type #1 (Test Note 2)' at row 2",
                "Imported 'Type #2 (Test Note 3)' at row 3",
                expect_last_record,
            ],
        )
        self.assert_urls(run, "/fkmodels/%s")


class NestedTestCase(BaseImportTestCase):
    serializer_name = "tests.data_app.wizard.NestedSerializer"

    def test_nested(self):
        run = self.upload_file("nested.csv")

        # Inspect unmatched columns and select choices
        self.check_columns(run, 2, 1)
        self.update_columns(
            run, {"Fkmodel": {"initial note": "fkmodel[notes]"}}
        )

        # Start data import process, wait for completion
        self.assertEqual(FKModel.objects.count(), 0)
        self.start_import(run, [])
        self.assert_status(run, 2)
        self.assert_records(
            run,
            [
                "Imported 'Type #1' at row 1",
                "Imported 'Type #2' at row 2",
            ],
        )
        self.assertEqual(FKModel.objects.count(), 2)
