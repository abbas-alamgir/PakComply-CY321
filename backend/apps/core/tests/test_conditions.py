"""The safe condition evaluator that replaced eval() (BUILD_SPEC Section 8.1)."""
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from apps.compliance.models import Requirement
from apps.core.conditions import ConditionError, evaluate_condition, validate_condition
from apps.core.testing import make_minimal_tenant, make_pdpb_framework

CTX = {
    'role': 'processor',
    'significant_flag': False,
    'handles_children': True,
    'handles_sensitive': False,
    'handles_critical': True,
    'sends_data_abroad': False,
    'uses_automated_decisions': False,
    'processes_biometric_data': False,
    'hosting_region': 'pk',
    'in_scope': True,
}


class EvaluateConditionTests(SimpleTestCase):
    def test_spec_examples(self):
        self.assertTrue(evaluate_condition('handles_children', CTX))
        self.assertTrue(evaluate_condition("role in ['processor', 'both']", CTX))
        self.assertTrue(evaluate_condition('handles_sensitive or handles_critical', CTX))
        self.assertFalse(evaluate_condition('sends_data_abroad', CTX))
        self.assertFalse(evaluate_condition('significant_flag', CTX))

    def test_operators(self):
        self.assertTrue(evaluate_condition('not sends_data_abroad', CTX))
        self.assertTrue(evaluate_condition('handles_children == True', CTX))
        self.assertTrue(evaluate_condition("role != 'controller'", CTX))
        self.assertTrue(evaluate_condition("role not in ('controller',)", CTX))
        self.assertFalse(evaluate_condition('handles_children and sends_data_abroad', CTX))
        self.assertTrue(evaluate_condition("(handles_children or significant_flag) and hosting_region == 'pk'", CTX))

    def test_blank_condition_is_true(self):
        self.assertTrue(evaluate_condition('', CTX))
        self.assertTrue(evaluate_condition('   ', CTX))
        self.assertTrue(evaluate_condition(None, CTX))

    def test_rejects_code_execution_attempts(self):
        attacks = [
            "__import__('os').system('echo pwned')",
            "().__class__.__bases__[0].__subclasses__()",
            "open('secrets.txt').read()",
            "role.upper()",
            "[x for x in (1, 2)]",
            "lambda: 1",
            "handles_children if role else significant_flag",
            "CTX",
            "1 + 1",
            "role[0]",
            "f'{role}'",
            "handles_children; import os",
        ]
        for expr in attacks:
            with self.subTest(expr=expr), self.assertRaises(ConditionError):
                evaluate_condition(expr, CTX)

    def test_rejects_unknown_names_and_bad_syntax(self):
        for expr in ('is_admin', 'handles_children and', "role in ['a', role]", 'x' * 600):
            with self.subTest(expr=expr[:30]), self.assertRaises(ConditionError):
                validate_condition(expr)


class RequirementConditionTests(TestCase):
    def setUp(self):
        self.framework = make_pdpb_framework()

    def _requirement(self, condition):
        return Requirement(
            id='R-TEST', framework=self.framework, ref='s.0', section='s.0', title='Test',
            plain_text='Test', applies_to='both', condition_expr=condition,
        )

    def test_invalid_condition_is_rejected_on_save(self):
        with self.assertRaises(ValidationError):
            self._requirement("__import__('os')").save()
        self.assertFalse(Requirement.objects.filter(id='R-TEST').exists())

    def test_valid_condition_saves_and_scopes(self):
        requirement = self._requirement('handles_children')
        requirement.save()
        tenant = make_minimal_tenant()
        self.assertFalse(requirement.is_applicable_to_tenant(tenant))
        tenant.handles_children = True
        self.assertTrue(requirement.is_applicable_to_tenant(tenant))

    def test_corrupt_stored_condition_never_hides_the_rule(self):
        requirement = self._requirement('handles_children')
        requirement.save()
        Requirement.objects.filter(pk='R-TEST').update(condition_expr='bogus_name')
        requirement.refresh_from_db()
        self.assertTrue(requirement.is_applicable_to_tenant(make_minimal_tenant()))
