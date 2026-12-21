"""Availability decisions never authorize stopping a live database."""

class RadiusActionDeferred(RuntimeError):
    """Raised only before any Radius signal when SQL prerequisites changed."""

def decide(database_ready, database_present, radius_ready, bad_database=0,
           bad_radius=0, bad_queue=0, bad_queue_full=0, requested=None):
    # A failed query is not evidence that mysqld is absent. Slow SQL, backups
    # and maintenance must not turn into an automatic database shutdown.
    absent = not database_ready and not database_present
    start_database = absent and (bad_database >= 3 or requested == 'database')
    radius_problem = (not radius_ready and bad_radius >= 3) or bad_queue >= 4 or bad_queue_full >= 2
    recover_radius = database_ready and (radius_problem or requested == 'radius')
    return {'database': bool(start_database), 'radius': bool(recover_radius),
            'unresponsive_live_database': bool(not database_ready and database_present)}


def radius_escalation_allowed(config):
    # Two explicit booleans; legacy flags and truthy strings never opt in.
    return (config.get('enabled') is True and
            config.get('automatic_radius_sigkill') is True and
            config.get('allow_sigkill_exact_radius') is True)

def radius_queue_retry_blocked(state, database_ready, radius_ready, queue, full, sql_blocked):
    """One recovery must clear the queue before another queue-driven restart."""
    probe=state.get('radius_queue_probe')
    if not probe:return False
    quiet=database_ready and radius_ready and not queue and not full and not sql_blocked
    probe['quiet_samples']=probe.get('quiet_samples',0)+1 if quiet else 0
    if probe['quiet_samples']>=4:
        state.pop('radius_queue_probe',None);state.pop('radius_retry_block',None)
        return False
    return bool(radius_ready and (queue or full) and (state.get('bad_queue',0)>=4 or state.get('bad_queue_full',0)>=2))
