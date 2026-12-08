from rest_framework import serializers

from .models import ResourceSnapshot, Resource, Person, Device, DataStore


class ResourceSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResourceSnapshot
        fields = [
            'id',
            'resource',
            'taken_at',
            'state_hash',
            'state_json',
        ]
        read_only_fields = ['id', 'taken_at', 'state_hash']


class ResourceSerializer(serializers.ModelSerializer):
    integration_type = serializers.ReadOnlyField(source='integration.type')
    snapshots_count = serializers.IntegerField(source='snapshots.count', read_only=True)

    class Meta:
        model = Resource
        fields = [
            'id',
            'tenant',
            'integration',
            'integration_type',
            'type',
            'external_id',
            'name',
            'owner_user_id',
            'region',
            'tags',
            'state_json',
            'first_seen',
            'last_seen',
            'snapshots_count',
        ]
        read_only_fields = ['id', 'first_seen', 'last_seen']


class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = [
            'id',
            'tenant',
            'user',
            'name',
            'email',
            'employment_status',
            'start_date',
            'end_date',
            'training_status',
            'background_check_doc_id',
        ]
        read_only_fields = ['id']


class DeviceSerializer(serializers.ModelSerializer):
    person_name = serializers.ReadOnlyField(source='person.name')

    class Meta:
        model = Device
        fields = [
            'id',
            'tenant',
            'person',
            'person_name',
            'serial_number',
            'hostname',
            'os',
            'os_version',
            'disk_encrypted',
            'screen_lock',
            'agent_last_check',
        ]
        read_only_fields = ['id']


class DataStoreSerializer(serializers.ModelSerializer):
    resource_name = serializers.ReadOnlyField(source='resource.name')

    class Meta:
        model = DataStore
        fields = [
            'id',
            'tenant',
            'resource',
            'resource_name',
            'name',
            'region',
            'in_pakistan',
            'encrypted_at_rest',
            'classification_status',
        ]
        read_only_fields = ['id']
