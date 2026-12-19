import { Component, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatGridListModule } from '@angular/material/grid-list';
import { DataService } from '../../../services/data-service';
import { Room } from '../../../model/room';
import { AddRoomDialog } from './add-room-dialog/add-room-dialog';
import { ConfirmRemoveRoomDialog } from './confirm-remove-room-dialog/confirm-remove-room-dialog';

@Component({
  imports: [MatButtonModule, MatCardModule, MatDialogModule, MatGridListModule, RouterLink],
  selector: 'fd-home-rooms',
  styleUrl: './home-rooms.scss',
  templateUrl: './home-rooms.html',
})
export class HomeRooms {
  private readonly route = inject(ActivatedRoute);
  private readonly dataService = inject(DataService);
  private readonly dialog = inject(MatDialog);

  readonly homeId = this.route.snapshot.paramMap.get('id') ?? '';
  readonly rooms = signal<Room[]>([]);

  constructor() {
    this.refreshRooms();
  }

  private refreshRooms(): void {
    this.dataService.getRoomsInHome(this.homeId).subscribe({
      next: (rooms) => this.rooms.set(rooms),
    });
  }

  addRoom(): void {
    const dialogRef = this.dialog.open(AddRoomDialog, {
      width: '420px',
      ariaLabel: 'Add room',
      data: { homeId: this.homeId },
    });

    dialogRef.afterClosed().subscribe((created: Room | undefined) => {
      if (created) {
        this.refreshRooms();
      }
    });
  }

  removeRoom(room: Room): void {
    const dialogRef = this.dialog.open(ConfirmRemoveRoomDialog, {
      width: '400px',
      ariaLabel: 'Confirm room removal',
      data: { roomName: room.name },
    });

    dialogRef.afterClosed().subscribe((confirmed: boolean | undefined) => {
      if (!confirmed) {
        return;
      }

      this.dataService.deleteRoom(room.id).subscribe({
        next: () => this.refreshRooms(),
      });
    });
  }
}
