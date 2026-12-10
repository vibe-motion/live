// Copy compressed video/audio samples into a new QuickTime movie and add the
// two pieces of movie metadata required by an Apple Live Photo:
//
//   - com.apple.quicktime.content.identifier
//   - com.apple.quicktime.still-image-time (timed metadata at the midpoint)
//
// Media samples stay compressed, so this pass does not reduce image or audio
// quality. The still-image-time sample matches the SInt8 0xFF marker emitted by
// the iPhone Camera app.

#import <AVFoundation/AVFoundation.h>
#import <CoreMedia/CoreMedia.h>
#import <Foundation/Foundation.h>

static NSString *const LivePhotoErrorDomain = @"com.local.LivePhotoMaker.NativeWriter";

static void Fail(NSString *message) {
    fprintf(stderr, "%s\n", message.UTF8String);
    exit(1);
}

static NSError *WriterError(NSInteger code, NSString *description) {
    return [NSError errorWithDomain:LivePhotoErrorDomain
                               code:code
                           userInfo:@{NSLocalizedDescriptionKey: description}];
}

static NSArray<AVAssetTrack *> *LoadTracks(AVAsset *asset,
                                            AVMediaType mediaType,
                                            NSError **error) {
    dispatch_semaphore_t loaded = dispatch_semaphore_create(0);
    __block NSArray<AVAssetTrack *> *tracks = nil;
    __block NSError *loadError = nil;
    [asset loadTracksWithMediaType:mediaType
                 completionHandler:^(NSArray<AVAssetTrack *> *result, NSError *resultError) {
                     tracks = result;
                     loadError = resultError;
                     dispatch_semaphore_signal(loaded);
                 }];
    dispatch_semaphore_wait(loaded, DISPATCH_TIME_FOREVER);
    if (error) {
        *error = loadError;
    }
    return tracks ?: @[];
}

static AVAssetReaderTrackOutput *MakeReaderOutput(AVAssetReader *reader,
                                                   AVAssetTrack *track,
                                                   NSError **error) {
    AVAssetReaderTrackOutput *output =
        [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:track
                                                   outputSettings:nil];
    output.alwaysCopiesSampleData = NO;
    if (![reader canAddOutput:output]) {
        if (error) {
            *error = WriterError(1, @"reader cannot add compressed track output");
        }
        return nil;
    }
    [reader addOutput:output];
    return output;
}

static AVAssetWriterInput *MakeWriterInput(AVAssetWriter *writer,
                                            AVAssetTrack *track,
                                            NSError **error) {
    NSArray *descriptions = track.formatDescriptions;
    CMFormatDescriptionRef formatHint = descriptions.count
        ? (__bridge CMFormatDescriptionRef)descriptions.firstObject
        : NULL;
    AVAssetWriterInput *input =
        [AVAssetWriterInput assetWriterInputWithMediaType:track.mediaType
                                          outputSettings:nil
                                        sourceFormatHint:formatHint];
    input.expectsMediaDataInRealTime = NO;
    if ([track.mediaType isEqualToString:AVMediaTypeVideo]) {
        input.transform = track.preferredTransform;
        // AVAssetWriter otherwise defaults to a 600-unit timestamp grid. Keep
        // the source grid so B-frame timestamps and the final frame are exact.
        if (track.naturalTimeScale > 0) {
            input.mediaTimeScale = track.naturalTimeScale;
        }
    }
    if (![writer canAddInput:input]) {
        if (error) {
            *error = WriterError(2, @"writer cannot add compressed track input");
        }
        return nil;
    }
    [writer addInput:input];
    return input;
}

static void PumpTrack(AVAssetReader *reader,
                      AVAssetReaderTrackOutput *output,
                      AVAssetWriterInput *input,
                      dispatch_group_t group,
                      NSString *label) {
    if (![reader startReading]) {
        Fail([NSString stringWithFormat:@"%@ reader failed to start: %@",
                                        label,
                                        reader.error.localizedDescription]);
    }

    dispatch_group_enter(group);
    dispatch_queue_t queue = dispatch_queue_create(
        [[NSString stringWithFormat:@"com.local.LivePhotoMaker.%@", label] UTF8String],
        DISPATCH_QUEUE_SERIAL);
    __block BOOL finished = NO;
    [input requestMediaDataWhenReadyOnQueue:queue usingBlock:^{
        if (finished) {
            return;
        }
        while (input.readyForMoreMediaData) {
            CMSampleBufferRef sample = [output copyNextSampleBuffer];
            if (!sample) {
                finished = YES;
                [input markAsFinished];
                dispatch_group_leave(group);
                return;
            }
            BOOL appended = [input appendSampleBuffer:sample];
            CFRelease(sample);
            if (!appended) {
                finished = YES;
                [reader cancelReading];
                [input markAsFinished];
                dispatch_group_leave(group);
                return;
            }
        }
    }];
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 4) {
            Fail(@"usage: live_photo_video_writer INPUT.mov OUTPUT.mov ASSET-UUID");
        }

        NSString *inputPath = [NSString stringWithUTF8String:argv[1]];
        NSString *outputPath = [NSString stringWithUTF8String:argv[2]];
        NSString *assetID = [NSString stringWithUTF8String:argv[3]];
        if (![[NSUUID alloc] initWithUUIDString:assetID]) {
            Fail(@"asset identifier is not a valid UUID");
        }
        if ([inputPath isEqualToString:outputPath]) {
            Fail(@"input and output paths must differ");
        }

        NSURL *inputURL = [NSURL fileURLWithPath:inputPath];
        NSURL *outputURL = [NSURL fileURLWithPath:outputPath];
        [[NSFileManager defaultManager] removeItemAtURL:outputURL error:nil];

        AVURLAsset *asset = [AVURLAsset URLAssetWithURL:inputURL
                                               options:@{
                                                   AVURLAssetPreferPreciseDurationAndTimingKey: @YES,
                                               }];
        NSError *error = nil;
        NSArray<AVAssetTrack *> *videoTracks = LoadTracks(asset, AVMediaTypeVideo, &error);
        if (error) {
            Fail([NSString stringWithFormat:@"video track loading failed: %@", error]);
        }
        NSArray<AVAssetTrack *> *audioTracks = LoadTracks(asset, AVMediaTypeAudio, &error);
        if (error) {
            Fail([NSString stringWithFormat:@"audio track loading failed: %@", error]);
        }
        AVAssetTrack *videoTrack = videoTracks.firstObject;
        AVAssetTrack *audioTrack = audioTracks.firstObject;
        if (!videoTrack) {
            Fail(@"input has no video track");
        }

        AVAssetWriter *writer = [[AVAssetWriter alloc] initWithURL:outputURL
                                                          fileType:AVFileTypeQuickTimeMovie
                                                             error:&error];
        if (!writer) {
            Fail([NSString stringWithFormat:@"writer init failed: %@", error]);
        }
        writer.shouldOptimizeForNetworkUse = YES;

        AVAssetReader *videoReader = [[AVAssetReader alloc] initWithAsset:asset error:&error];
        if (!videoReader) {
            Fail([NSString stringWithFormat:@"video reader init failed: %@", error]);
        }
        AVAssetReaderTrackOutput *videoOutput = MakeReaderOutput(videoReader, videoTrack, &error);
        AVAssetWriterInput *videoInput = MakeWriterInput(writer, videoTrack, &error);
        if (!videoOutput || !videoInput) {
            Fail(error.localizedDescription);
        }

        AVAssetReader *audioReader = nil;
        AVAssetReaderTrackOutput *audioOutput = nil;
        AVAssetWriterInput *audioInput = nil;
        if (audioTrack) {
            audioReader = [[AVAssetReader alloc] initWithAsset:asset error:&error];
            if (!audioReader) {
                Fail([NSString stringWithFormat:@"audio reader init failed: %@", error]);
            }
            audioOutput = MakeReaderOutput(audioReader, audioTrack, &error);
            audioInput = MakeWriterInput(writer, audioTrack, &error);
            if (!audioOutput || !audioInput) {
                Fail(error.localizedDescription);
            }
        }

        AVMutableMetadataItem *identifier = [AVMutableMetadataItem metadataItem];
        identifier.key = @"com.apple.quicktime.content.identifier";
        identifier.keySpace = AVMetadataKeySpaceQuickTimeMetadata;
        identifier.value = assetID;
        identifier.dataType = (__bridge NSString *)kCMMetadataBaseDataType_UTF8;
        writer.metadata = @[identifier];

        NSString *stillImageTimeKey = @"com.apple.quicktime.still-image-time";
        NSDictionary *metadataSpecification = @{
            (__bridge NSString *)kCMMetadataFormatDescriptionMetadataSpecificationKey_Identifier:
                [@"mdta/" stringByAppendingString:stillImageTimeKey],
            (__bridge NSString *)kCMMetadataFormatDescriptionMetadataSpecificationKey_DataType:
                (__bridge NSString *)kCMMetadataBaseDataType_SInt8,
        };
        CMFormatDescriptionRef metadataDescription = NULL;
        OSStatus formatStatus = CMMetadataFormatDescriptionCreateWithMetadataSpecifications(
            kCFAllocatorDefault,
            kCMMetadataFormatType_Boxed,
            (__bridge CFArrayRef)@[metadataSpecification],
            &metadataDescription);
        if (formatStatus != noErr || !metadataDescription) {
            Fail([NSString stringWithFormat:@"metadata format creation failed: %d",
                                            (int)formatStatus]);
        }
        AVAssetWriterInput *metadataInput =
            [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeMetadata
                                              outputSettings:nil
                                            sourceFormatHint:metadataDescription];
        CFRelease(metadataDescription);
        // Native iPhone Live Photos use a 600-unit metadata clock and a single
        // tick for the still-image-time marker.
        metadataInput.mediaTimeScale = 600;
        AVAssetWriterInputMetadataAdaptor *metadataAdaptor =
            [AVAssetWriterInputMetadataAdaptor assetWriterInputMetadataAdaptorWithAssetWriterInput:metadataInput];
        if (![writer canAddInput:metadataInput]) {
            Fail(@"writer cannot add still-image-time metadata input");
        }
        [writer addInput:metadataInput];

        if (![writer startWriting]) {
            Fail([NSString stringWithFormat:@"writer failed to start: %@", writer.error]);
        }
        [writer startSessionAtSourceTime:kCMTimeZero];

        AVMutableMetadataItem *stillImageTime = [AVMutableMetadataItem metadataItem];
        stillImageTime.key = stillImageTimeKey;
        stillImageTime.keySpace = AVMetadataKeySpaceQuickTimeMetadata;
        // SInt8 -1 serializes as 0xFF, matching native Camera Live Photos.
        stillImageTime.value = @(-1);
        stillImageTime.dataType = (__bridge NSString *)kCMMetadataBaseDataType_SInt8;

        CMTime midpoint = CMTimeConvertScale(
            CMTimeMultiplyByFloat64(asset.duration, 0.5),
            600,
            kCMTimeRoundingMethod_RoundHalfAwayFromZero);
        CMTimeRange markerRange = CMTimeRangeMake(midpoint, CMTimeMake(1, 600));
        if (![metadataAdaptor appendTimedMetadataGroup:
                [[AVTimedMetadataGroup alloc] initWithItems:@[stillImageTime]
                                                  timeRange:markerRange]]) {
            Fail([NSString stringWithFormat:@"could not append still-image-time: %@",
                                            writer.error]);
        }
        [metadataInput markAsFinished];

        dispatch_group_t pumps = dispatch_group_create();
        PumpTrack(videoReader, videoOutput, videoInput, pumps, @"video");
        if (audioTrack) {
            PumpTrack(audioReader, audioOutput, audioInput, pumps, @"audio");
        }
        dispatch_group_wait(pumps, DISPATCH_TIME_FOREVER);

        if (videoReader.status != AVAssetReaderStatusCompleted ||
            (audioReader && audioReader.status != AVAssetReaderStatusCompleted)) {
            [writer cancelWriting];
            Fail([NSString stringWithFormat:@"media passthrough failed: video=%ld audio=%ld",
                                            (long)videoReader.status,
                                            (long)(audioReader ? audioReader.status : AVAssetReaderStatusCompleted)]);
        }

        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        [writer finishWritingWithCompletionHandler:^{
            dispatch_semaphore_signal(done);
        }];
        dispatch_semaphore_wait(done, DISPATCH_TIME_FOREVER);
        if (writer.status != AVAssetWriterStatusCompleted) {
            Fail([NSString stringWithFormat:@"writer failed: %@", writer.error]);
        }

        printf("wrote %s; still-image-time=%.6f; duration=%.6f\n",
               outputPath.UTF8String,
               CMTimeGetSeconds(midpoint),
               CMTimeGetSeconds(asset.duration));
    }
    return 0;
}
