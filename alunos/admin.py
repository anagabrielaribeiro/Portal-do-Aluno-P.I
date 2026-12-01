from django.contrib import admin, messages
from autenticacao.models import LogAuditoria
from autenticacao.views import obter_ip
from .models import Aluno
from django.db import transaction
from django.template.response import TemplateResponse
from django.core.mail import send_mail  


# ferramente interna da instituição usa pra criar, editar e gerecianr dados
# classe que configura como o Aluno aparece dentro do admin
class AlunoAdmin(admin.ModelAdmin):

    list_display = ('nome', 'cpf_mascarado', 'situacao_atual')# list_display define quais colunas aparecem na listagem de alunos dentro do admin
    search_fields = ('nome', 'ra') 
    actions = ['anonimizar_aluno']

    def get_exclude(self, request, obj=None):
        if request.user.is_superuser:
            return None
        return ('cpf', 'rg', 'endereco', 'telefone')


    def get_readonly_fields(self, request, obj=None):
        campos = ['ra', 'cpf_hash', 'dados_anonimizados', 'data_ultima_alteracao_contato']
        if not request.user.is_superuser:
            campos += ['cpf_mascarado', 'rg_mascarado'] # só a versão mascarada
        return campos

    # só usuario cadastra aluno 
    def has_add_permission(self, request):
        return request.user.is_superuser

    # não apaga aluno pelo admin, ou desativa ou anonimiza
    def has_delete_permission(self, request, obj=None):
        return False

    # premissão de anonimizar só superusuario
    def has_anonimizar_permission(self, request):
        return request.user.is_superuser


    # @admin.action define o texto que aparece no menu suspenso pra essa ação
    @admin.action(description='Anonimizar dados pessoais do aluno', permissions=['anonimizar'])
    def anonimizar_aluno(self, request, queryset): 
        
        # anonimiza um aluno por vez
        if queryset.count() != 1:
            self.message_user(request, 'Selecione apenas um aluno por vez', messages.ERROR)
            return

        aluno = queryset.first()
        if aluno.dados_anonimizados:
            self.message_user(request, 'Este aluno já foi anonimizado', messages.WARNING)
            return

        # mostra a tela pedindo confirmação
        if request.POST.get('confirmar_anonimizacao') != 'sim':
            contexto = {
                **self.admin_site.each_context(request),
                'title': 'Confirmar anonimização',
                'opts': self.model._meta,
                'aluno': aluno,
            }
            return TemplateResponse(request, 'admin/alunos/confirmar_anonimizacao.html', contexto)        
        
         # guarda o e-mail ANTES de anonimizar, porque o anonimizar() apaga o e-mail do usuário
        email_aluno = aluno.usuario.email

        # pega o pedido pendente só para citar o protocolo no e-mail (pode não existir)
        pedido = aluno.solicitacoes_exclusao.filter(status='pendente').first()
        texto_protocolo = f' (protocolo {pedido.id})' if pedido else ''

        # só anonimiza se tiver a segunda confirmação 
        with transaction.atomic():
            aluno.anonimizar()    

            LogAuditoria.objects.create(
                usuario= request.user,
                acao= LogAuditoria.Acao.ANONIMIZACAO,
                risco= LogAuditoria.Risco.CRITICO,
                ip_origem= obter_ip(request),
                detalhes= f'Aluno id {aluno.pk} anonimizado'
            )
        
        enviado = False
        if email_aluno:
            try:
                send_mail(
                    subject='Pedido de exclusão de dados concluído',
                    message=(
                        f'Seu pedido de exclusão{texto_protocolo} foi concluído. '
                        'Seus dados pessoais foram removidos. '
                        'Por obrigação legal, mantemos apenas registros acadêmicos e '
                        'financeiros, sem identificação. Este é o último e-mail que '
                        'enviaremos para este endereço, que foi removido dos nossos registros.'
                    ),
                    from_email=None,               # usa o DEFAULT_FROM_EMAIL do settings
                    recipient_list=[email_aluno],  # o e-mail guardado 
                )
                enviado = True
            except Exception:
                pass

        if enviado:
            self.message_user(request, 'Aluno anonimizado e e-mail de aviso enviado', messages.SUCCESS)
        else:
            self.message_user(request, 'Aluno anonimizado, mas o e-mail de aviso NÃO foi enviado', messages.WARNING)


admin.site.register(Aluno, AlunoAdmin)