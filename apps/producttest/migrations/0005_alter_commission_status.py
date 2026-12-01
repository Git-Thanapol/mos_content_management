from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('producttest', '0004_make_start_date_optional'),
    ]

    operations = [
        migrations.AlterField(
            model_name='commission',
            name='status',
            field=models.CharField(choices=[('รอกรอกค่าคอม', 'รอกรอกค่าคอม'), ('รอจ่ายค่าคอม', 'รอจ่ายค่าคอม'), ('จ่ายค่าคอมเรียบร้อย', 'จ่ายค่าคอมเรียบร้อย'), ('ไม่ผ่าน', 'ไม่ผ่าน')], default='รอกรอกค่าคอม', max_length=30, verbose_name='สถานะค่าคอม'),
        ),
    ]
