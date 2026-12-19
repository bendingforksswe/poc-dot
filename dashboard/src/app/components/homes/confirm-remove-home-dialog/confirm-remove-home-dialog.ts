import { Component, inject } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';

export interface ConfirmRemoveHomeDialogData {
  homeName: string;
}

@Component({
  imports: [MatButtonModule, MatDialogModule],
  templateUrl: './confirm-remove-home-dialog.html',
  styleUrl: './confirm-remove-home-dialog.scss',
})
export class ConfirmRemoveHomeDialog {
  readonly data = inject<ConfirmRemoveHomeDialogData>(MAT_DIALOG_DATA);
  private readonly dialogRef = inject(MatDialogRef<ConfirmRemoveHomeDialog>);

  cancel(): void {
    this.dialogRef.close(false);
  }

  confirm(): void {
    this.dialogRef.close(true);
  }
}
