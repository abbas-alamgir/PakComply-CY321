"""
Phase 3 API (BUILD_SPEC 8.3-8.5, 12.2): ROPA, vendors, transfers, notice register
and the policy analyzer.

Roles (BUILD_SPEC 12.3): admin, dpo, engineer and auditor read; admin and dpo edit.
Employees get 403. Auditors never write (403). Another organisation's record is 404.
"""
from __future__ import annotations

import csv
import io

from django.db import transaction
from django.db.models import Max, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember
from apps.evidence.services import MAX_BYTES

from . import policy_analyzer
from .data_tests import run_data_tests
from .models import (
    CrossBorderTransfer,
    DataCategory,
    DataStore,
    PolicyAnalysis,
    PolicyDocument,
    ProcessingActivity,
    Vendor,
)
from .serializers_phase3 import (
    DataCategorySerializer,
    DataStoreWriteSerializer,
    PolicyAnalysisSerializer,
    PolicyCreateSerializer,
    PolicyDocumentSerializer,
    ProcessingActivitySerializer,
    TransferSerializer,
    VendorSerializer,
)

LEADS = (ADMIN, DPO)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)


def _check_role(request):
    role = getattr(request.user, 'role', '')
    allowed = READERS if request.method in ('GET', 'HEAD', 'OPTIONS') else LEADS
    if role not in allowed:
        raise PermissionDenied('Your role does not allow this action.')


class _Base:
    permission_classes = [IsTenantMember, AuditorReadOnly]
    pagination_class = None  # registers are small; same plain-list shape as the Phase 2 lists
    model = None
    audit_name = ''

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _check_role(request)

    def get_queryset(self):
        return self.model.objects.for_tenant(self.request.user.tenant_id)

    def perform_create(self, serializer):
        obj = serializer.save(tenant_id=self.request.user.tenant_id)
        audit.record(self.request, f'{self.audit_name}_created', obj=obj)
        run_data_tests(self.request.user.tenant_id)

    def perform_update(self, serializer):
        obj = serializer.save()
        audit.record(self.request, f'{self.audit_name}_updated', obj=obj)
        run_data_tests(self.request.user.tenant_id)

    def perform_destroy(self, instance):
        audit.record(self.request, f'{self.audit_name}_deleted', obj=instance)
        instance.delete()
        run_data_tests(self.request.user.tenant_id)


def crud(model, serializer, name, ordering=None):
    attrs = {'model': model, 'serializer_class': serializer, 'audit_name': name}
    lst = type(f'{model.__name__}ListView', (_Base, generics.ListCreateAPIView), dict(attrs))
    det = type(f'{model.__name__}DetailView', (_Base, generics.RetrieveUpdateDestroyAPIView), dict(attrs))
    return lst, det


DataStoreList, DataStoreDetail = crud(DataStore, DataStoreWriteSerializer, 'data_store')
VendorList, VendorDetail = crud(Vendor, VendorSerializer, 'vendor')
TransferList, TransferDetail = crud(CrossBorderTransfer, TransferSerializer, 'transfer')
_ActivityList, ActivityDetail = crud(ProcessingActivity, ProcessingActivitySerializer, 'activity')


class ActivityList(_ActivityList):
    def get_queryset(self):
        return super().get_queryset().prefetch_related('categories', 'data_stores', 'vendors')

    def perform_create(self, serializer):
        obj = serializer.save(tenant_id=self.request.user.tenant_id, owner=self.request.user)
        audit.record(self.request, 'activity_created', obj=obj)
        run_data_tests(self.request.user.tenant_id)


class DataCategoryList(_Base, generics.ListCreateAPIView):
    """The global seed list plus the organisation's own categories."""
    model = DataCategory
    serializer_class = DataCategorySerializer
    audit_name = 'data_category'

    def get_queryset(self):
        return DataCategory.objects.filter(Q(tenant_id=self.request.user.tenant_id) | Q(tenant__isnull=True))

    def perform_create(self, serializer):
        code = serializer.validated_data['code']
        if DataCategory.objects.filter(Q(tenant_id=self.request.user.tenant_id) | Q(tenant__isnull=True),
                                       code=code).exists():
            raise ValidationError({'code': ['A category with this code already exists.']})
        super().perform_create(serializer)


class DataCategoryDetail(_Base, generics.RetrieveUpdateDestroyAPIView):
    """Only the organisation's own categories can change; the global list is read-only."""
    model = DataCategory
    serializer_class = DataCategorySerializer
    audit_name = 'data_category'


# --- CSV import and export (BUILD_SPEC 8.3) -------------------------------------------

CSV_COLUMNS = ['name', 'purpose', 'legal_basis', 'legal_basis_note', 'categories', 'subject_types',
               'retention_period_days', 'retention_mechanism', 'cross_border', 'destination_countries',
               'children_data', 'age_verification', 'parental_consent', 'automated_decisions',
               'explicit_consent_obtained', 'sensitive_condition']
LIST_COLUMNS = {'categories', 'subject_types', 'destination_countries'}
BOOL_COLUMNS = {'cross_border', 'children_data', 'age_verification', 'parental_consent', 'automated_decisions',
                'explicit_consent_obtained'}
MAX_IMPORT_ROWS = 2000


def _cell(value) -> str:
    """Neutralise spreadsheet formulas (CSV injection)."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def _csv_response(rows, filename):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    resp = HttpResponse(buf.getvalue(), content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


def _parse_bool(value: str):
    v = value.strip().lower()
    if v in ('', 'no', 'false', '0', 'n'):
        return False
    if v in ('yes', 'true', '1', 'y'):
        return True
    raise ValueError('use yes or no')


class ActivityImportView(APIView):
    """GET: the CSV template. POST: import; every row is checked before anything is saved."""
    permission_classes = [IsTenantMember, AuditorReadOnly]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(responses={(200, 'text/csv'): OpenApiTypes.STR})
    def get(self, request):
        _check_role(request)
        return _csv_response([['Payroll', 'Pay staff salaries', 'contract', '', 'name;contact_email;financial',
                               'employees', '2555', 'Deleted by the HR system after 7 years', 'no', '',
                               'no', 'no', 'no', 'no', 'no', '']], 'ropa_template.csv')

    @extend_schema(request={'multipart/form-data': {'type': 'object', 'properties': {
        'file': {'type': 'string', 'format': 'binary'}}}}, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        _check_role(request)
        upload = request.FILES.get('file')
        if upload is None:
            raise ValidationError({'file': ['Choose a CSV file.']})
        if upload.size > MAX_BYTES:
            raise ValidationError({'file': ['The file is larger than 20 MB.']})
        try:
            text = upload.read().decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValidationError({'file': ['Save the file as UTF-8 CSV.']}) from exc
        reader = csv.DictReader(io.StringIO(text))
        missing = [c for c in ('name',) if c not in (reader.fieldnames or [])]
        if missing:
            raise ValidationError({'file': ['The header row must include: name.']})
        tenant_id = request.user.tenant_id
        cats = {c.code: c.pk for c in DataCategory.objects.filter(Q(tenant_id=tenant_id) | Q(tenant__isnull=True))}
        errors, valid = [], []
        for n, row in enumerate(reader, start=2):  # row 1 is the header
            if n - 1 > MAX_IMPORT_ROWS:
                errors.append({'row': n, 'errors': {'file': [f'At most {MAX_IMPORT_ROWS} rows per import.']}})
                break
            data, row_errors = {}, {}
            for col in CSV_COLUMNS:
                raw = (row.get(col) or '').strip()
                if raw.startswith("'") and raw[1:2] in ('=', '+', '-', '@'):
                    raw = raw[1:]
                if col in LIST_COLUMNS:
                    items = [x.strip() for x in raw.split(';') if x.strip()]
                    if col == 'categories':
                        unknown = [x for x in items if x not in cats]
                        if unknown:
                            row_errors[col] = [f'Unknown category codes: {", ".join(unknown)}']
                        items = [cats[x] for x in items if x in cats]
                    data[col] = items
                elif col in BOOL_COLUMNS:
                    try:
                        data[col] = _parse_bool(raw)
                    except ValueError:
                        row_errors[col] = ['Use yes or no.']
                elif col == 'retention_period_days':
                    data[col] = raw or None
                elif raw:
                    data[col] = raw
            s = ProcessingActivitySerializer(data=data, context={'request': request})
            if not s.is_valid():
                row_errors.update(s.errors)
            if row_errors:
                errors.append({'row': n, 'errors': row_errors})
            else:
                valid.append(s)
        if errors:
            return Response({'error': {'code': 'csv_invalid', 'message': 'Nothing was imported. Fix these rows.',
                                       'fields': {}}, 'rows': errors}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            for s in valid:
                s.save(tenant_id=tenant_id, owner=request.user)
        audit.record(request, 'activities_imported', details={'count': len(valid)})
        run_data_tests(tenant_id)
        return Response({'imported': len(valid)}, status=status.HTTP_201_CREATED)


class RopaExportView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(responses={(200, 'text/csv'): OpenApiTypes.STR})
    def get(self, request):
        _check_role(request)
        rows = []
        for a in ProcessingActivity.objects.for_tenant(request.user.tenant_id).prefetch_related('categories'):
            row = []
            for col in CSV_COLUMNS:
                v = getattr(a, col)
                if col == 'categories':
                    v = ';'.join(c.code for c in v.all())
                elif col in LIST_COLUMNS:
                    v = ';'.join(v)
                elif col in BOOL_COLUMNS:
                    v = 'yes' if v else 'no'
                row.append(v)
            rows.append(row)
        audit.record(request, 'ropa_exported', details={'count': len(rows)})
        return _csv_response(rows, 'ropa.csv')


# --- Policies (BUILD_SPEC 8.5) ----------------------------------------------------------

class PolicyListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(operation_id='policies_list', responses=PolicyDocumentSerializer(many=True))
    def get(self, request):
        _check_role(request)
        docs = PolicyDocument.objects.for_tenant(request.user.tenant_id).prefetch_related('analyses')
        return Response(PolicyDocumentSerializer(docs, many=True).data)

    @extend_schema(request=PolicyCreateSerializer, responses={201: PolicyDocumentSerializer})
    def post(self, request):
        _check_role(request)
        s = PolicyCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        source, url, file_ref = s.validated_data['source'], s.validated_data.get('url', ''), ''
        try:
            if source == 'paste':
                text = s.validated_data.get('text', '')
            elif source == 'url':
                if not url:
                    raise ValidationError({'url': ['Give the address of the privacy notice.']})
                text = policy_analyzer.text_from_url(url)
            else:
                upload = s.validated_data.get('file')
                if upload is None:
                    raise ValidationError({'file': ['Choose a PDF or DOCX file.']})
                if upload.size > MAX_BYTES:
                    raise ValidationError({'file': ['The file is larger than 20 MB.']})
                file_ref = upload.name[:255]
                text = policy_analyzer.text_from_file(upload)
        except policy_analyzer.AnalyzerError as exc:
            raise ValidationError({'source': [str(exc)]}) from exc
        text = (text or '').strip()
        if not text:
            raise ValidationError({'text': ['No text was found in the notice.']})
        if len(text) > policy_analyzer.MAX_TEXT:
            raise ValidationError({'text': ['The notice is longer than 200,000 characters.']})
        tenant_id = request.user.tenant_id
        with transaction.atomic():
            last = PolicyDocument.objects.for_tenant(tenant_id).select_for_update().aggregate(v=Max('version'))['v']
            doc = PolicyDocument.objects.create(
                tenant_id=tenant_id, source=source, url=url, file_ref=file_ref, text=text,
                language=policy_analyzer.detect_languages(text)['primary'], version=(last or 0) + 1,
                uploaded_by=request.user,
            )
        audit.record(request, 'policy_added', obj=doc, details={'version': doc.version})
        return Response(PolicyDocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class PolicyDetailView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(responses=PolicyDocumentSerializer)
    def get(self, request, pk):
        _check_role(request)
        doc = get_object_or_404(PolicyDocument.objects.for_tenant(request.user.tenant_id), pk=pk)
        return Response(PolicyDocumentSerializer(doc).data)


class PolicyAnalyzeView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(request=None, responses={201: PolicyAnalysisSerializer})
    def post(self, request, pk):
        _check_role(request)
        doc = get_object_or_404(PolicyDocument.objects.for_tenant(request.user.tenant_id), pk=pk)
        outcome = policy_analyzer.analyse(doc)
        audit.record(request, 'policy_analyzed', obj=doc,
                     details={'analyzer': outcome.analysis.analyzer, 'score': outcome.analysis.score})
        return Response(PolicyAnalysisSerializer(outcome.analysis).data, status=status.HTTP_201_CREATED)


class PolicyAnalysisView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(responses=PolicyAnalysisSerializer)
    def get(self, request, pk):
        _check_role(request)
        doc = get_object_or_404(PolicyDocument.objects.for_tenant(request.user.tenant_id), pk=pk)
        analysis = PolicyAnalysis.objects.filter(policy_document=doc).order_by('-created_at').first()
        if analysis is None:
            return Response({'error': {'code': 'not_analyzed', 'message': 'This notice has not been analysed yet.',
                                       'fields': {}}}, status=status.HTTP_404_NOT_FOUND)
        return Response(PolicyAnalysisSerializer(analysis).data)
