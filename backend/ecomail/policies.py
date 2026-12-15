from common.policies import StaffPolicy, register
from ecomail.models import Contact, ContactLog

register(Contact, ContactLog)(StaffPolicy)
