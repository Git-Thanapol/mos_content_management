from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pagemanager', '0002_category_ads_stock'),
    ]

    operations = [
        migrations.AddField(
            model_name='facebookpage',
            name='image',
            field=models.ImageField(blank=True, null=True, upload_to='pagemanager/pages/', verbose_name='รูป'),
        ),
    ]
