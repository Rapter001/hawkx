"""One MySQL connection for all application features."""
import os
from sqlalchemy.engine import URL, make_url


def database_url():
    # Separate values avoid URL-escaping passwords containing @, :, / or #.
    if os.getenv('DATABASE_URL'):
        url = make_url(os.environ['DATABASE_URL'])
        if url.drivername not in ('mysql', 'mysql+pymysql'):
            raise RuntimeError('HAWK X now requires MySQL. Remove the old DATABASE_URL and fill MYSQL_* in .env.')
        return url.set(drivername='mysql+pymysql').update_query_dict({'charset': 'utf8mb4'})
    try:
        port = int(os.getenv('MYSQL_PORT', '3306'))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise RuntimeError('MYSQL_PORT must be a number from 1 to 65535.') from None
    return URL.create('mysql+pymysql', username=os.getenv('MYSQL_USER', 'hawkx'),
                      password=os.getenv('MYSQL_PASSWORD', ''),
                      host=os.getenv('MYSQL_HOST', '127.0.0.1'), port=port,
                      database=os.getenv('MYSQL_DATABASE', 'hawkx'), query={'charset': 'utf8mb4'})
