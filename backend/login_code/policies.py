from common.policies import StaffPolicy, register
from login_code.models import LoginCode

register(LoginCode)(StaffPolicy)
