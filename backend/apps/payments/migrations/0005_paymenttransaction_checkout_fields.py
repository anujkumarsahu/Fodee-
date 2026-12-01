from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0004_paymentrefund_idempotency_key"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymenttransaction",
            name="provider_payment_reference",
            field=models.CharField(blank=True, max_length=128),
        ),
        migrations.AddField(
            model_name="paymenttransaction",
            name="checkout_url",
            field=models.URLField(blank=True, max_length=2048),
        ),
        migrations.AddField(
            model_name="paymenttransaction",
            name="checkout_data",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
