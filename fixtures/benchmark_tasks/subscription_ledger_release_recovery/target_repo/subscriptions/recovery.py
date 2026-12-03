class ReleaseRecovery:
    def __init__(self,state): self.state=state
    def recover_release(self,run_id): raise NotImplementedError
    def resume_recovery(self,run_id): raise NotImplementedError
    def rollback_recovery(self,run_id): raise NotImplementedError
    def export_audit(self,run_id): raise NotImplementedError
