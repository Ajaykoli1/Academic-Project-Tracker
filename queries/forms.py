from django import forms
from projects.models import Project
from .models import QueryMessage, StudentQuery


class StudentQueryForm(forms.ModelForm):
    class Meta:
        model = StudentQuery
        fields = ['project', 'subject', 'category', 'description', 'attachment']
        widgets = {
            'project': forms.Select(attrs={'class': 'form-select'}),
            'subject': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Concise subject of your query'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Describe your question or issue in detail...'}),
            'attachment': forms.FileInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        if student:
            self.fields['project'].queryset = Project.objects.filter(student=student)
            self.fields['project'].required = False


class QueryMessageForm(forms.ModelForm):
    class Meta:
        model = QueryMessage
        fields = ['message', 'attachment']
        widgets = {
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Type your message...'}),
            'attachment': forms.FileInput(attrs={'class': 'form-control'}),
        }
