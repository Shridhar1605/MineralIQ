"""Read deployment state without reinterpreting saved quality results."""


def deployment_status(c):
    row=c.execute('SELECT version FROM active_classifier').fetchone()
    version=row['version'] if row else None
    last=c.execute('SELECT * FROM classifier_deployments WHERE version IS NOT DISTINCT FROM %s ORDER BY id DESC LIMIT 1',(version,)).fetchone()
    if last:last={**last,'created_at':last['created_at'].isoformat()}
    return {'version':version,'status':last['activation_mode'] if last else ('standard' if version else 'baseline'),
            'deployment':last,'expert_validated':False,'rollback_available':bool(version)}
