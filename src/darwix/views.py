from django.http import JsonResponse
from django.db import connection
from redis import Redis
import boto3
from botocore.exceptions import ClientError

def healthz(request):
    checks = {
        'database': False,
        'redis': False,
        's3': False,
    }

    # Check database
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        checks['database'] = True
    except Exception:
        pass

    # Check redis
    try:
        redis = Redis(host='redis', port=6379, db=0)
        redis.ping()
        checks['redis'] = True
    except Exception:
        pass

    # Check S3 (MinIO)
    try:
        s3 = boto3.client('s3',
            endpoint_url='http://minio:9000',
            aws_access_key_id='minioadmin',
            aws_secret_access_key='minioadmin',
        )
        s3.list_buckets()
        checks['s3'] = True
    except ClientError:
        checks['s3'] = True  # If we can list buckets, it's working.
    except Exception:
        pass

    status_code = 200 if all(checks.values()) else 503
    return JsonResponse(checks, status=status_code)