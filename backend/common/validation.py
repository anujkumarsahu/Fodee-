"""Duplicate-entry protection shared by serializers. The database constraints are the final guard; these give clear messages."""
from rest_framework import serializers


class UniqueNameMixin:
    """Rejects a name that already exists (ignoring case and extra spaces) inside the same scope.

    Set ``unique_name_scope`` to the field names that define "the same place", e.g. ("branch",) for menu categories.
    """

    unique_name_scope: tuple = ()
    unique_name_label = "record"
    unique_name_field = "name"  # e.g. "title" for campaigns and blog posts

    def validate(self, attrs):
        attrs = super().validate(attrs)
        field = self.unique_name_field
        if field in attrs and isinstance(attrs[field], str):
            attrs[field] = " ".join(attrs[field].split())
        name = attrs.get(field, getattr(self.instance, field, None))
        if name:
            model = self.Meta.model
            scope = {f: attrs.get(f, getattr(self.instance, f, None)) for f in self.unique_name_scope}
            qs = model.objects.filter(**{f"{field}__iexact": name}, **scope)
            if any(f.name == "is_deleted" for f in model._meta.get_fields()):
                qs = qs.filter(is_deleted=False)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({field: f"A {self.unique_name_label} named “{name}” already exists here."})
        return attrs
