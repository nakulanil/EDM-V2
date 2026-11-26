from django import forms
from django.utils import timezone
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from .models import Teacher
from .allocation_v2_setup import create_draft, build_plan
from .allocation_v2_validation import AllocationValidationError, DutyLimits


class V2SetupForm(forms.Form):
    name = forms.CharField(max_length=100)
    session_type = forms.ChoiceField(choices=[('non_split','Non-split'),('split','Split')])
    split_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type':'date'}),
        help_text='First day of pool 2; leave blank for non-split.')
    room_capacity = forms.IntegerField(min_value=1, max_value=2147483647, initial=50)
    buffer = forms.IntegerField(min_value=0, max_value=2147483647, initial=0)
    booking_deadline = forms.DateTimeField(widget=forms.DateTimeInput(attrs={'type':'datetime-local'}))
    morning_start = forms.TimeField(initial='09:00', widget=forms.TimeInput(attrs={'type':'time'}))
    morning_end = forms.TimeField(initial='12:00', widget=forms.TimeInput(attrs={'type':'time'}))
    evening_start = forms.TimeField(initial='15:00', widget=forms.TimeInput(attrs={'type':'time'}))
    evening_end = forms.TimeField(initial='18:00', widget=forms.TimeInput(attrs={'type':'time'}))
    excel_file = forms.FileField(label='Exam Excel file')
    practical_excel_file = forms.FileField(required=False, label='Practical duty Excel file')

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for p in (1,2):
            for c,label in Teacher.ROLE_CHOICES:
                key=f'p{p}_{c}'
                self.fields[key]=forms.BooleanField(required=False,label=label)
                for b in ('minimum','maximum'):
                    self.fields[f'{key}_{b}']=forms.IntegerField(required=False,min_value=0,
                        max_value=2147483647,label=b.capitalize())

    def clean(self):
        d=super().clean()
        if self.errors:
            return d
        split=d['session_type']=='split'
        if split != bool(d['split_date']):
            self.add_error('split_date','Required for split; must be blank otherwise.')
        if not d['morning_start'] < d['morning_end'] <= d['evening_start'] < d['evening_end']:
            raise forms.ValidationError('Shift timings must be ordered and non-overlapping.')
        if d['booking_deadline'] <= timezone.now():
            self.add_error('booking_deadline','Deadline must be in the future.')
        d['rules']={}
        for p in ((1,2) if split else (1,)):
            rules={}
            for c,_ in Teacher.ROLE_CHOICES:
                key=f'p{p}_{c}'
                if d[key]:
                    lo,hi=d[f'{key}_minimum'],d[f'{key}_maximum']
                    if lo is None or hi is None or lo>hi:
                        self.add_error(f'{key}_maximum','Enter both bounds with minimum <= maximum.')
                    else:
                        rules[c]=DutyLimits(lo,hi)
            if not rules:
                self.add_error(None,f'Pool {p}: select at least one category with valid bounds.')
            d['rules'][p]=rules
        return d


def setup_view(model_admin,request):
    if not model_admin.has_add_permission(request):
        raise PermissionDenied
    from .admin import parse_xlsx
    form=V2SetupForm(request.POST or None,request.FILES or None)
    plan=None
    saved=None
    if request.method=='POST' and form.is_valid():
        d=form.cleaned_data
        try:
            rows=parse_xlsx(d['excel_file'])
            practical=parse_xlsx(d['practical_excel_file']) if d['practical_excel_file'] else []
        except Exception:
            form.add_error(None,'Unable to read Excel file. Use a valid .xlsx workbook.')
        else:
            try:
                if request.POST.get('action')=='save':
                    saved,plan=create_draft(d,rows,practical)
                else:
                    plan=build_plan(d,rows,practical,dict(Teacher.objects.filter(user__is_active=True).values_list('faculty_id','role')))
            except AllocationValidationError as exc:
                form.add_error(None,str(exc))
    groups=[(p,[(form[f'p{p}_{c}'],form[f'p{p}_{c}_minimum'],form[f'p{p}_{c}_maximum'])
                for c,_ in Teacher.ROLE_CHOICES]) for p in (1,2)]
    summaries=[]
    if plan:
        for p, pp in plan.quotas.items():
            summaries.append({'position':p,'required':pp.required,'quotas':pp.quotas.items()})
    return TemplateResponse(request,'admin/session_v2_setup.html',{
        **model_admin.admin_site.each_context(request),'title':'Create V2 session (draft only)',
        'opts':model_admin.model._meta,'form':form,'groups':groups,
        'general_fields':[form[n] for n in V2SetupForm.base_fields],
        'summaries':summaries,'saved':saved})
