import { AsyncPipe, JsonPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatGridListModule } from '@angular/material/grid-list';
import { Observable } from 'rxjs';
import { Device } from '../../model/device';
import { DataService } from '../../services/data-service';

@Component({
  imports: [AsyncPipe, JsonPipe, MatCardModule, MatGridListModule],
  selector: 'fd-devices',
  styleUrl: './devices.scss',
  templateUrl: './devices.html',
})
export class Devices {
  private readonly dataService = inject(DataService);

  readonly devices$: Observable<Device[]> = this.dataService.getDevices();
}
