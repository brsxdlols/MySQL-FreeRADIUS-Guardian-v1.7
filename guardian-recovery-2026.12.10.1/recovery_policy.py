"""Availability decisions never authorize stopping a live database."""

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
