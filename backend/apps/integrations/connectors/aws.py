"""
AWS (BUILD_SPEC 8.8) with boto3, read-only. Attach the AWS managed policy
``SecurityAudit`` to an IAM role (preferred, assumed with an external ID) or
to an IAM user.

Credential (JSON, stored encrypted): either ``role_arn`` + ``external_id``
(PakComply's own AWS identity assumes the role) or ``access_key_id`` +
``secret_access_key``. ``config_json.regions`` limits the RDS regions;
otherwise every region enabled for the account is read.

Read: S3 list_buckets, get_bucket_location, get_bucket_encryption,
get_public_access_block, get_bucket_policy_status; RDS describe_db_instances
(StorageEncrypted, PubliclyAccessible). Never object or row contents.
"""
from __future__ import annotations

import re
from typing import Any

from .base import BaseConnector, ConnectorError, TransientConnectorError, credential_json

ROLE_RE = re.compile(r'^arn:aws[a-z-]*:iam::\d{12}:role/[\w+=,.@/-]{1,512}$')
REGION_RE = re.compile(r'^[a-z]{2}(-[a-z]+)+-\d$')
THROTTLE_CODES = {'Throttling', 'ThrottlingException', 'RequestLimitExceeded', 'SlowDown', 'ServiceUnavailable',
                  'InternalError'}
DENIED_CODES = {'AccessDenied', 'AccessDeniedException', 'UnauthorizedOperation', 'InvalidClientTokenId',
                'SignatureDoesNotMatch', 'ExpiredToken', 'AuthFailure'}
# "Not configured" answers that are a valid result, not an error.
NO_ENCRYPTION = {'ServerSideEncryptionConfigurationNotFoundError'}
NO_PAB = {'NoSuchPublicAccessBlockConfiguration'}
NO_POLICY = {'NoSuchBucketPolicy'}


def _code(exc) -> str:
    return (getattr(exc, 'response', None) or {}).get('Error', {}).get('Code', '')


def _raise_for(exc, what: str):
    code = _code(exc)
    if code in THROTTLE_CODES:
        raise TransientConnectorError(f'AWS throttled {what}; will retry.') from None
    if code in DENIED_CODES:
        raise ConnectorError(f'AWS refused {what} ({code}). Check the SecurityAudit policy.') from None
    raise ConnectorError(f'AWS error during {what} ({code or type(exc).__name__}).') from None


class AwsConnector(BaseConnector):
    provider_name = 'AWS'

    def __init__(self, integration, session=None):
        super().__init__(integration)
        self._session = session

    def session(self):
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError

        if self._session is not None:
            return self._session
        cred = credential_json(self)
        if cred.get('role_arn'):
            if not ROLE_RE.match(cred['role_arn']) or not cred.get('external_id'):
                raise ConnectorError('AWS needs a valid role_arn and its external_id.')
            try:
                assumed = boto3.client('sts').assume_role(RoleArn=cred['role_arn'], RoleSessionName='pakcomply',
                                                          ExternalId=cred['external_id'], DurationSeconds=3600)
            except ClientError as exc:
                _raise_for(exc, 'assume_role')
            except BotoCoreError:
                raise TransientConnectorError('Could not reach AWS STS.') from None
            c = assumed['Credentials']
            return boto3.Session(aws_access_key_id=c['AccessKeyId'], aws_secret_access_key=c['SecretAccessKey'],
                                 aws_session_token=c['SessionToken'])
        if cred.get('access_key_id') and cred.get('secret_access_key'):
            return boto3.Session(aws_access_key_id=cred['access_key_id'],
                                 aws_secret_access_key=cred['secret_access_key'])
        raise ConnectorError('AWS needs role_arn + external_id, or access_key_id + secret_access_key.')

    def regions(self, session) -> list[str]:
        from botocore.exceptions import ClientError

        wanted = [r for r in (self.integration.config_json or {}).get('regions') or [] if REGION_RE.match(str(r))]
        if wanted:
            return wanted
        try:
            out = session.client('ec2', region_name='us-east-1').describe_regions(AllRegions=False)
        except ClientError as exc:
            _raise_for(exc, 'describe_regions')
        return sorted(r['RegionName'] for r in out.get('Regions', []))

    def collect(self) -> list[dict[str, Any]]:
        from botocore.exceptions import BotoCoreError

        session = self.session()
        try:
            return self._buckets(session) + self._databases(session)
        except BotoCoreError:
            raise TransientConnectorError('Could not reach AWS.') from None

    @staticmethod
    def _optional(call, missing: set[str], default, what: str):
        """Run one per-resource call: a "not configured" code gives ``default``; access denied gives None."""
        from botocore.exceptions import ClientError

        try:
            return call()
        except ClientError as exc:
            code = _code(exc)
            if code in missing:
                return default
            if code in DENIED_CODES:
                return None
            _raise_for(exc, what)

    def _buckets(self, session) -> list[dict[str, Any]]:
        from botocore.exceptions import ClientError

        s3 = session.client('s3', region_name='us-east-1')
        try:
            buckets = s3.list_buckets().get('Buckets', [])
        except ClientError as exc:
            _raise_for(exc, 'list_buckets')
        items = []
        for b in buckets:
            name = b['Name']
            loc = self._optional(lambda n=name: s3.get_bucket_location(Bucket=n), set(), None, 'get_bucket_location')
            region = '' if loc is None else (loc.get('LocationConstraint') or 'us-east-1')
            region = 'eu-west-1' if region == 'EU' else region
            enc = self._optional(lambda n=name: s3.get_bucket_encryption(Bucket=n), NO_ENCRYPTION, {},
                                 'get_bucket_encryption')
            rules = (enc or {}).get('ServerSideEncryptionConfiguration', {}).get('Rules', [])
            algo = next((r.get('ApplyServerSideEncryptionByDefault', {}).get('SSEAlgorithm') for r in rules), None)
            pab = self._optional(lambda n=name: s3.get_public_access_block(Bucket=n), NO_PAB, {},
                                 'get_public_access_block')
            flags = (pab or {}).get('PublicAccessBlockConfiguration', {})
            status = self._optional(lambda n=name: s3.get_bucket_policy_status(Bucket=n), NO_POLICY, {},
                                    'get_bucket_policy_status')
            items.append({
                'raw_type': 'storage_bucket',
                'provider': 'aws',
                'id': f'arn:aws:s3:::{name}',
                'name': name,
                'region': region,
                'encrypted': None if enc is None else bool(algo),
                'encryption_type': algo or 'None',
                'public_access_blocked': None if pab is None else (
                    bool(flags) and all(flags.get(k) for k in ('BlockPublicAcls', 'IgnorePublicAcls',
                                                               'BlockPublicPolicy', 'RestrictPublicBuckets'))),
                'policy_public': None if status is None else bool(status.get('PolicyStatus', {}).get('IsPublic')),
                'tags': {},
            })
        return items

    def _databases(self, session) -> list[dict[str, Any]]:
        from botocore.exceptions import ClientError

        items = []
        for region in self.regions(session):
            rds = session.client('rds', region_name=region)
            try:
                pages = list(rds.get_paginator('describe_db_instances').paginate())
            except ClientError as exc:
                if _code(exc) in DENIED_CODES | {'OptInRequired'}:
                    continue  # region not usable by this credential: skip, do not fail the run
                _raise_for(exc, 'describe_db_instances')
            for page in pages:
                for db in page.get('DBInstances', []):
                    tags = {t['Key']: t['Value'] for t in db.get('TagList', []) if 'Key' in t}
                    items.append({
                        'raw_type': 'relational_database',
                        'provider': 'aws',
                        'id': db.get('DBInstanceArn') or f"rds:{region}:{db['DBInstanceIdentifier']}",
                        'name': db['DBInstanceIdentifier'],
                        'engine': db.get('Engine', ''),
                        'region': region,
                        'storage_encrypted': bool(db.get('StorageEncrypted')),
                        'publicly_accessible': bool(db.get('PubliclyAccessible')),
                        'multi_az': bool(db.get('MultiAZ')),
                        'backup_retention_days': db.get('BackupRetentionPeriod', 0),
                        'tags': tags,
                    })
        return items
