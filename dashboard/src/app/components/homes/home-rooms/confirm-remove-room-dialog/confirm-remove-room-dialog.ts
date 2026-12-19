import { Component, inject } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';

export interface ConfirmRemoveRoomDialogData {
  roomName: string;
}

@Component({
  imports: [MatButtonModule, MatDialogModule],
  templateUrl: './confirm-remove-room-dialog.html',
  styleUrl: './confirm-remove-room-dialog.scss',
})
export class ConfirmRemoveRoomDialog {
  readonly data = inject<ConfirmRemoveRoomDialogData>(MAT_DIALOG_DATA);
  private readonly dialogRef = inject(MatDialogRef<ConfirmRemoveRoomDialog>);

  cancel(): void {
    this.dialogRef.close(false);
  }

  confirm(): void {
    this.dialogRef.close(true);
  }
}
