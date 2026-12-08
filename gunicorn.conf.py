import os

bind = '0.0.0.0:' + os.getenv('PORT', '8000')
workers = int(os.getenv('WEB_CONCURRENCY', '2'))
threads = 4
timeout = 120
accesslog = '-'
errorlog = '-'
# Trust forwarding only from the explicitly configured platform proxy addresses.
forwarded_allow_ips = os.getenv('FORWARDED_ALLOW_IPS', '127.0.0.1')
