from django.db import migrations, models
import django.db.models.deletion


ROLES = [('deputy_superintendent', 'Deputy Superintendent'), ('adhoc', 'Adhoc'), ('permanent', 'Permanent'), ('guest', 'Guest Teacher')]


class Migration(migrations.Migration):
    dependencies = [('teachers', '0036_session_room_capacity')]

    operations = [
        migrations.CreateModel(
            name='SessionAllocationPolicy',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('session_type', models.CharField(choices=[('non_split', 'Non-split'), ('split', 'Split')], max_length=10)),
                ('split_date', models.DateField(blank=True, null=True, help_text='First date of pool 2; earlier dates belong to pool 1.')),
                ('session', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='allocation_policy', to='teachers.session')),
            ],
            options={'constraints': [models.CheckConstraint(condition=(models.Q(session_type='non_split', split_date__isnull=True) | models.Q(session_type='split', split_date__isnull=False)), name='edm_v2_policy_split_date_valid')]},
        ),
        migrations.CreateModel(
            name='AllocationPool',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('position', models.PositiveSmallIntegerField(choices=[(1, 'Pool 1'), (2, 'Pool 2')])),
                ('policy', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='pools', to='teachers.sessionallocationpolicy')),
            ],
            options={'ordering': ['position'], 'constraints': [
                models.CheckConstraint(condition=models.Q(position__in=[1, 2]), name='edm_v2_pool_position_valid'),
                models.UniqueConstraint(fields=['policy', 'position'], name='edm_v2_unique_pool_position'),
            ]},
        ),
        migrations.CreateModel(
            name='PoolCategoryRule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('category', models.CharField(choices=ROLES, max_length=25)),
                ('minimum', models.PositiveIntegerField()),
                ('maximum', models.PositiveIntegerField()),
                ('pool', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='category_rules', to='teachers.allocationpool')),
            ],
            options={'constraints': [
                models.UniqueConstraint(fields=['pool', 'category'], name='edm_v2_unique_pool_category'),
                models.CheckConstraint(condition=models.Q(category__in=['permanent', 'adhoc', 'guest', 'deputy_superintendent']), name='edm_v2_category_valid'),
                models.CheckConstraint(condition=models.Q(minimum__gte=0, maximum__gte=models.F('minimum')), name='edm_v2_category_bounds_valid'),
            ]},
        ),
        migrations.CreateModel(
            name='PoolTeacherAllocation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('category', models.CharField(choices=ROLES, max_length=25)),
                ('minimum', models.PositiveIntegerField()),
                ('maximum', models.PositiveIntegerField()),
                ('practical_credits', models.PositiveIntegerField(default=0, help_text='Credits budgeted to this pool, not necessarily the number of theory duties removed.')),
                ('final_duties', models.PositiveIntegerField()),
                ('pool', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='teacher_allocations', to='teachers.allocationpool')),
                ('teacher', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pool_allocations', to='teachers.teacher')),
            ],
            options={'constraints': [
                models.UniqueConstraint(fields=['pool', 'teacher'], name='edm_v2_unique_pool_teacher'),
                models.CheckConstraint(condition=models.Q(category__in=['permanent', 'adhoc', 'guest', 'deputy_superintendent']), name='edm_v2_teacher_category_valid'),
                models.CheckConstraint(condition=models.Q(minimum__gte=0, maximum__gte=models.F('minimum'), final_duties__gte=models.F('minimum'), final_duties__lte=models.F('maximum'), practical_credits__gte=0), name='edm_v2_teacher_bounds_valid'),
            ]},
        ),
    ]
