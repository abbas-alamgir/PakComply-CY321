from rest_framework import serializers

from .models import Evidence


class EvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Evidence
        fields = [
            'id',
            'tenant',
            'control',
            'source',
            'test_result',
            'document_id',
            'file',
            'file_name',
            'file_size',
            'mime_type',
            'captured_at',
            'hash',
            'retention_until',
        ]
        read_only_fields = ['id', 'captured_at', 'hash', 'file_size']
